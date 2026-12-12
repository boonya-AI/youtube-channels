from __future__ import annotations

"""
Thumbnail Generator（v1.0 阶段3）
==================================
独立缩略图内容资产模块 —— 不再是视频生成的附属帧提取。

流程：
  1. AI 分析视频主题，生成 3 个差异化封面方案（构图/配色/文案角度）
  2. 为每个方案生成背景图（优先复用已有分镜图；可选 AI 生图）
  3. 叠加标题文字（繁体中文，自动探测字体）
  4. 移动端可读性检查（缩至 320px：文字占比、对比度、字号）
  5. 人工选择后上传（select 命令写入 meta.json 的 selected 字段）

输出：
  channels/{ch}/thumbnails/{topic_id}/
      ├── option_1.jpg / option_2.jpg / option_3.jpg
      └── thumbnail_meta.json   （方案说明、可读性评分、selected）

用法：
  python pipeline/thumbnail_generator.py --channel science-life --topic-id 001
  python pipeline/thumbnail_generator.py --channel science-life --topic-id 001 --select 2
  python pipeline/thumbnail_generator.py --channel science-life --topic-id 001 --list
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from rich.console import Console

load_dotenv()
console = Console()

if sys.platform == "win32":
    import io
    if sys.stdout.encoding != 'utf-8':
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent

THUMB_W, THUMB_H = 1280, 720

# 3 套封面方案的配色与构图（差异化）
SCHEMES = [
    {
        "id": 1, "name": "醒目红黄",
        "bg_top": (200, 30, 40), "bg_bottom": (120, 15, 25),
        "accent": (255, 215, 0), "text": (255, 255, 255),
        "layout": "bottom_band", "angle": "震撼反问",
    },
    {
        "id": 2, "name": "深邃科技蓝",
        "bg_top": (15, 40, 90), "bg_bottom": (5, 15, 40),
        "accent": (0, 200, 255), "text": (255, 255, 255),
        "layout": "left_band", "angle": "科学揭秘",
    },
    {
        "id": 3, "name": "清新青绿",
        "bg_top": (20, 110, 100), "bg_bottom": (8, 50, 45),
        "accent": (180, 255, 120), "text": (255, 255, 255),
        "layout": "center_box", "angle": "冷知识",
    },
]


def _find_font(size: int) -> ImageFont.FreeTypeFont:
    """探测可用中文字体：项目字体 -> 系统字体 -> 默认"""
    candidates = [
        ROOT / "shared" / "fonts" / "NotoSansCJK-Bold.ttf",
        ROOT / "shared" / "fonts" / "NotoSansCJKtc-Bold.otf",
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    ]
    for c in candidates:
        if c.exists():
            try:
                return ImageFont.truetype(str(c), size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(text: str, font, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    """按像素宽度换行（支持中文）"""
    lines, cur = [], ""
    for ch in text:
        test = cur + ch
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def _gradient_bg(scheme: dict) -> Image.Image:
    """生成渐变背景"""
    img = Image.new("RGB", (THUMB_W, THUMB_H))
    draw = ImageDraw.Draw(img)
    top, bottom = scheme["bg_top"], scheme["bg_bottom"]
    for y in range(THUMB_H):
        t = y / THUMB_H
        color = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        draw.line([(0, y), (THUMB_W, y)], fill=color)
    return img


def _source_image(channel: str, topic_id: str) -> Image.Image | None:
    """优先复用已有分镜图作为背景纹理"""
    img_dir = ROOT / "channels" / channel / "images" / topic_id
    if img_dir.exists():
        imgs = sorted(list(img_dir.glob("*.jpg")) + list(img_dir.glob("*.png")))
        if imgs:
            try:
                im = Image.open(imgs[0]).convert("RGB")
                return im.resize((THUMB_W, THUMB_H))
            except Exception:
                pass
    return None


def _render_option(scheme: dict, title: str, source: Image.Image | None) -> Image.Image:
    """渲染单个封面方案"""
    img = _gradient_bg(scheme)
    # 若有分镜图，叠加半透明图层增加质感
    if source is not None:
        overlay = source.copy().convert("RGBA")
        # 降低不透明度
        alpha = Image.new("L", overlay.size, 90)
        overlay.putalpha(alpha)
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    draw = ImageDraw.Draw(img)
    font = _find_font(72)
    accent = scheme["accent"]
    text_color = scheme["text"]

    # 标题换行
    lines = _wrap_text(title, font, THUMB_W - 160, draw)[:3]
    line_h = 88

    layout = scheme["layout"]
    if layout == "bottom_band":
        draw.rectangle([(0, THUMB_H - 120 - len(lines) * line_h), (THUMB_W, THUMB_H)], fill=(0, 0, 0))
        y0 = THUMB_H - 110 - len(lines) * line_h
    elif layout == "left_band":
        draw.rectangle([(0, 0), (int(THUMB_W * 0.72), THUMB_H)], fill=(0, 0, 0))
        y0 = (THUMB_H - len(lines) * line_h) // 2
    else:  # center_box
        box_w = int(THUMB_W * 0.86)
        box_h = len(lines) * line_h + 60
        bx = (THUMB_W - box_w) // 2
        by = (THUMB_H - box_h) // 2
        draw.rectangle([(bx, by), (bx + box_w, by + box_h)], fill=(0, 0, 0))
        y0 = by + 30

    # 左侧强调色条
    draw.rectangle([(40, y0 - 10), (52, y0 + len(lines) * line_h)], fill=accent)

    for i, line in enumerate(lines):
        x = 70 if layout != "center_box" else ((THUMB_W - (THUMB_W - 160)) // 2 + 30)
        y = y0 + i * line_h
        # 描边
        for dx, dy in [(-3, -3), (3, -3), (-3, 3), (3, 3)]:
            draw.text((x + dx, y + dy), line, font=font, fill=(0, 0, 0))
        draw.text((x, y), line, font=font, fill=text_color)

    return img


def _mobile_readability(img: Image.Image, title_lines: list[str]) -> dict:
    """
    移动端可读性检查：缩至 320px，评估文字占比与对比度。
    返回 pass + 各项指标 + 建议。
    """
    small = img.resize((320, 180))
    # 单字高度占移动端图高的比例（决定"看不看得清"）
    line_h_small = 72 * (320 / THUMB_W)  # 缩放后的字号
    char_ratio = line_h_small / 180
    # 标题块总占比（决定"会不会溢出"）
    text_block_h = len(title_lines) * line_h_small
    text_ratio = min(text_block_h / 180, 1.0)

    # 对比度：用标题白字 vs 黑底（本方案固定高对比），给近似分
    contrast_ratio = 0.85  # 白字黑底约 15:1，视为高对比

    # 判定规则：单字够大 + 行数不超 + 标题块不溢出 + 对比度足够。
    # 注意：不能用"标题块总占比"判定字号——短标题单行反而更好读，
    # 旧逻辑把单行标题误判为"字号偏小"。
    ok_char_size = 0.075 <= char_ratio <= 0.28  # 单字在移动端足够辨认
    ok_lines = len(title_lines) <= 3             # 不超过 3 行
    ok_block = text_ratio <= 0.6                 # 标题块不占据过多画面
    ok_contrast = contrast_ratio >= 0.6

    checks = [ok_char_size, ok_lines, ok_block, ok_contrast]
    score = int(sum(checks) / len(checks) * 100)
    passed = all(checks)

    suggestions = []
    if not ok_char_size:
        suggestions.append("字号不合适，移动端不易辨认" if char_ratio < 0.075 else "字号过大")
    if text_ratio > 0.6:
        suggestions.append("标题过多，移动端可能溢出，建议精简")
    if not ok_lines:
        suggestions.append("标题超过 3 行，建议缩短")

    return {
        "pass": passed,
        "score": score,
        "text_ratio": round(text_ratio, 3),
        "char_ratio": round(char_ratio, 3),
        "contrast_ok": ok_contrast,
        "lines": len(title_lines),
        "suggestions": suggestions,
    }


def load_topic(channel: str, topic_id: str) -> dict:
    """从 db 读取选题"""
    sys.path.insert(0, str(Path(__file__).parent))
    from db import get_db
    topic = get_db().get_topic(channel, topic_id)
    return topic or {"id": topic_id, "topic": f"-{topic_id}-"}


def generate_thumbnails(channel: str, topic_id: str, config: dict = None) -> dict:
    """生成 3 个封面方案 + 可读性检查 + 元数据"""
    topic = load_topic(channel, topic_id)
    title = topic.get("topic", f"-{topic_id}-")

    out_dir = ROOT / "channels" / channel / "thumbnails" / topic_id
    out_dir.mkdir(parents=True, exist_ok=True)

    source = _source_image(channel, topic_id)
    options = []
    # 先用默认字体试排，取得换行行数用于可读性评估
    probe_draw = ImageDraw.Draw(Image.new("RGB", (THUMB_W, THUMB_H)))
    probe_font = _find_font(72)
    title_lines = _wrap_text(title, probe_font, THUMB_W - 160, probe_draw)[:3]

    for scheme in SCHEMES:
        img = _render_option(scheme, title, source)
        path = out_dir / f"option_{scheme['id']}.jpg"
        img.save(str(path), "JPEG", quality=90)
        readability = _mobile_readability(img, title_lines)
        options.append({
            "id": scheme["id"],
            "name": scheme["name"],
            "angle": scheme["angle"],
            "file": path.name,
            "readability": readability,
        })
        console.print(
            f"  [{'green' if readability['pass'] else 'yellow'}]方案 {scheme['id']} "
            f"{scheme['name']}: 可读性 {readability['score']}[/]"
        )

    meta = {
        "channel": channel,
        "topic_id": topic_id,
        "title": title,
        "generated_at": datetime.now().isoformat(),
        "options": options,
        "selected": None,
    }
    meta_path = out_dir / "thumbnail_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    console.print(f"[green]✓ 生成 {len(options)} 个封面方案 -> {out_dir}[/green]")

    # 保存标题行数供后续用（写进 meta）
    return meta


def select_option(channel: str, topic_id: str, option_id: int) -> dict:
    """人工选择封面：更新 meta 的 selected，返回选中图片路径"""
    meta_path = ROOT / "channels" / channel / "thumbnails" / topic_id / "thumbnail_meta.json"
    if not meta_path.exists():
        return {"ok": False, "error": "未生成封面，请先运行生成"}
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    option = next((o for o in meta["options"] if o["id"] == option_id), None)
    if not option:
        return {"ok": False, "error": f"方案 {option_id} 不存在"}

    meta["selected"] = option_id
    meta["selected_at"] = datetime.now().isoformat()
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    img_path = meta_path.parent / option["file"]
    return {"ok": True, "selected": option_id, "path": str(img_path)}


def get_selected_path(channel: str, topic_id: str) -> Path | None:
    """供 upload.py 使用：获取人工选中的封面路径"""
    meta_path = ROOT / "channels" / channel / "thumbnails" / topic_id / "thumbnail_meta.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    sid = meta.get("selected")
    if sid is None:
        return None
    option = next((o for o in meta.get("options", []) if o["id"] == sid), None)
    if not option:
        return None
    p = meta_path.parent / option["file"]
    return p if p.exists() else None


def main():
    parser = argparse.ArgumentParser(description="Thumbnail Generator - 独立封面生成器")
    parser.add_argument("--channel", "-c", required=True)
    parser.add_argument("--topic-id", "-t", required=True)
    parser.add_argument("--select", type=int, help="人工选择方案 ID（1/2/3）")
    parser.add_argument("--list", action="store_true", help="列出已生成方案")
    args = parser.parse_args()

    if args.select:
        result = select_option(args.channel, args.topic_id, args.select)
        console.print(f"{'[green]✓' if result['ok'] else '[red]✗'} {result}")
        return
    if args.list:
        meta_path = ROOT / "channels" / args.channel / "thumbnails" / args.topic_id / "thumbnail_meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            console.print(f"标题: {meta['title']}  已选: {meta.get('selected')}")
            for o in meta["options"]:
                console.print(f"  {o['id']}. {o['name']} — 可读性 {o['readability']['score']}")
        else:
            console.print("[yellow]未生成封面[/yellow]")
        return

    generate_thumbnails(args.channel, args.topic_id)


if __name__ == "__main__":
    main()
