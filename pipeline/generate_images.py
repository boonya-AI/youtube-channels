from __future__ import annotations

"""
分镜图片生成器 - 解析脚本的画面描述，调用文生图服务生成配图
支持 Pollinations.ai（免费无需Key）/ SiliconFlow FLUX.1（需Key）

用法:
  python pipeline/generate_images.py --channel science-life --topic-id 001
"""

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

load_dotenv()

# Windows GBK 编码修复：强制 UTF-8（仅在被其他脚本导入时未包装的情况下）
import sys, io
if sys.platform == "win32" and not hasattr(sys.stdout, 'encoding') or (hasattr(sys.stdout, 'encoding') and sys.stdout.encoding != 'utf-8'):
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console(force_terminal=True)

ROOT = Path(__file__).parent.parent

# ─────────────────────────── 默认配置 ───────────────────────────

DEFAULT_IMAGE_SIZE = "1920x1080"   # 视频 16:9 比例
DEFAULT_PROVIDER = "pollinations"   # 默认用 Pollinations（免费）
POLLINATIONS_URL = "https://image.pollinations.ai/prompt"
SILICONFLOW_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_SILICONFLOW_MODEL = "black-forest-labs/FLUX.1-schnell"


# ─────────────────────────── 脚本解析 ───────────────────────────

SEGMENT_HEADER = re.compile(
    r"^\**\[(HOOK|SEGMENT\s*\d*|CTA)[^\]]*\]\**",
    re.IGNORECASE,
)
VISUAL_LINE = re.compile(r"^\**[畫画]面[：:]\**\s*(.+)", re.IGNORECASE)
NARRATION_LINE = re.compile(r"^\**旁白[：:]\**\s*(.+)", re.IGNORECASE)


def parse_storyboard(script_content: str) -> list[dict]:
    """解析分镜格式脚本，返回分镜列表"""
    body = script_content.split("---", 1)[-1] if "---" in script_content else script_content

    shots: list[dict] = []
    current_label: str | None = None
    current_narration_lines: list[str] = []
    current_visual: str = ""

    def _flush():
        if current_label is None:
            return
        narration = " ".join(current_narration_lines).strip()
        if " ---" in narration:
            narration = narration.split(" ---")[0].strip()
        if narration or current_visual:
            shots.append({
                "index": len(shots) + 1,
                "label": current_label,
                "narration": narration,
                "visual_prompt": current_visual.strip(),
            })

    for line in body.splitlines():
        stripped = line.strip()

        if re.match(r"^#+\s*Part\s*[34]", stripped, re.IGNORECASE):
            break

        hdr = SEGMENT_HEADER.match(stripped)
        if hdr:
            _flush()
            full_label = stripped.strip("*").lstrip("[").split("]")[0].strip()
            current_label = full_label
            current_narration_lines = []
            current_visual = ""
            continue

        if current_label is None:
            continue

        vm = VISUAL_LINE.match(stripped)
        if vm:
            current_visual = vm.group(1).strip()
            continue

        nm = NARRATION_LINE.match(stripped)
        if nm:
            current_narration_lines.append(nm.group(1).strip())
            continue

        if stripped and not stripped.startswith("```") and not stripped.startswith("#"):
            current_narration_lines.append(stripped)

    _flush()
    shots = [s for s in shots if s["narration"] or s["visual_prompt"]]
    return shots


# ─────────────────────────── 文生图：Pollinations（免费） ───────────────────────────


def generate_image_pollinations(
    prompt: str,
    output_path: Path,
    width: int = 1920,
    height: int = 1080,
    retries: int = 3,
) -> bool:
    """
    调用 Pollinations.ai 文生图 API —— 完全免费，无需 API Key。
    返回是否成功。
    """
    # URL 编码 prompt
    from urllib.parse import quote
    encoded_prompt = quote(prompt[:2000], safe="")

    url = f"{POLLINATIONS_URL}/{encoded_prompt}?width={width}&height={height}&nologo=true&seed={int(time.time()) % 10000}"

    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=120)
            if resp.status_code == 200:
                output_path.write_bytes(resp.content)
                return True
            elif resp.status_code == 429 or resp.status_code >= 500:
                wait = 2 ** attempt
                console.print(f"  [yellow]Pollinations 返回 {resp.status_code}，等待 {wait}s...[/yellow]")
                time.sleep(wait)
                continue
            else:
                console.print(f"  [red]Pollinations 返回 {resp.status_code}: {resp.text[:100]}[/red]")
                if attempt < retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                return False
        except requests.Timeout:
            console.print(f"  [yellow]请求超时，重试 {attempt + 1}/{retries}...[/yellow]")
            time.sleep(2 ** attempt)
        except Exception as e:
            console.print(f"  [red]生成异常: {e}[/red]")
            if attempt < retries - 1:
                time.sleep(2 ** attempt)

    return False


# ─────────────────────────── 文生图：SiliconFlow（需Key） ───────────────────────────


def generate_image_siliconflow(
    prompt: str,
    output_path: Path,
    api_key: str,
    model: str = DEFAULT_SILICONFLOW_MODEL,
    image_size: str = DEFAULT_IMAGE_SIZE,
    num_steps: int = 4,
    retries: int = 3,
) -> bool:
    """调用 SiliconFlow 文生图 API"""
    url = f"{SILICONFLOW_BASE_URL}/image/generations"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "prompt": prompt[:2000],
        "image_size": image_size,
        "num_inference_steps": num_steps,
        "guidance_scale": 0,
        "batch_size": 1,
    }

    for attempt in range(retries):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=120)
            if resp.status_code == 429:
                wait = 2 ** attempt
                console.print(f"  [yellow]速率限制，等待 {wait}s 后重试...[/yellow]")
                time.sleep(wait)
                continue
            if resp.status_code != 200:
                console.print(f"  [red]API 返回 {resp.status_code}: {resp.text[:200]}[/red]")
                if attempt < retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                return False
            data = resp.json()
            images = data.get("images") or data.get("data") or []
            if not images:
                console.print(f"  [red]API 返回数据中无图片字段: {list(data.keys())}[/red]")
                return False
            img_item = images[0]
            if img_item.get("url"):
                img_resp = requests.get(img_item["url"], timeout=60)
                img_resp.raise_for_status()
                output_path.write_bytes(img_resp.content)
            elif img_item.get("b64_json"):
                output_path.write_bytes(base64.b64decode(img_item["b64_json"]))
            else:
                console.print(f"[red]图片数据格式未知: {list(img_item.keys())}[/red]")
                return False
            return True
        except requests.Timeout:
            console.print(f"[yellow]请求超时，重试 {attempt + 1}/{retries}...[/yellow]")
            time.sleep(2 ** attempt)
        except Exception as e:
            console.print(f"[red]生成异常: {e}[/red]")
            if attempt < retries - 1:
                time.sleep(2 ** attempt)

    return False


# ─────────────────────────── 主流程 ───────────────────────────

def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def find_script_file(channel: str, topic_id: str) -> Path:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    matches = list(scripts_dir.glob(f"{topic_id}_*.md"))
    if not matches:
        raise FileNotFoundError(
            f"找不到选题 {topic_id} 的脚本文件，请先运行 generate_script.py"
        )
    return matches[0]


def generate_images(
    channel: str,
    topic_id: str,
    config: dict,
    provider: str = DEFAULT_PROVIDER,
    model: str = "",
    image_size: str = DEFAULT_IMAGE_SIZE,
    force: bool = False,
) -> list[dict]:
    """
    核心函数：解析脚本分镜 → 逐个生成图片 → 保存到 channels/{channel}/images/{topic_id}/
    支持两种图片服务：
      - pollinations（默认）：完全免费，无需 Key
      - siliconflow：需要 SILICONFLOW_API_KEY
    """
    # 解析尺寸
    w, h = 1920, 1080
    if image_size and "x" in image_size:
        try:
            w_str, h_str = image_size.split("x")
            w, h = int(w_str), int(h_str)
        except ValueError:
            pass

    # 检查 SiliconFlow key（如果选了 siliconflow）
    api_key = ""
    if provider == "siliconflow":
        api_key = os.environ.get("SILICONFLOW_API_KEY", "")
        if not api_key:
            console.print("[yellow]⚠️ 未找到 SILICONFLOW_API_KEY，回退到 Pollinations（免费）[/yellow]")
            provider = "pollinations"

    # 读取脚本
    script_file = find_script_file(channel, topic_id)
    console.print(f"\n[bold cyan]📖 读取脚本: {script_file.name}[/bold cyan]")
    script_content = script_file.read_text(encoding="utf-8")

    # 解析分镜
    shots = parse_storyboard(script_content)
    if not shots:
        raise ValueError("脚本中未找到任何分镜段落，请确认脚本格式包含 [HOOK] / [SEGMENT] / [CTA]")

    console.print(f"[green]✓ 解析到 {len(shots)} 个分镜段落[/green]")
    console.print(f"[cyan]🎨 图片服务: {'Pollinations（免费）' if provider == 'pollinations' else f'SiliconFlow ({model})'}[/cyan]")

    # 准备图片输出目录
    images_dir = ROOT / "channels" / channel / "images" / topic_id
    images_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("生成分镜图片", total=len(shots))

        for shot in shots:
            idx = shot["index"]
            label = shot["label"]
            visual = shot["visual_prompt"]

            img_path = images_dir / f"{idx:02d}_{label.replace(' ', '_').replace(':', '-')}.jpg"
            shot["image_path"] = str(img_path)

            # 如果图片已存在且不强制重新生成，直接跳过
            if img_path.exists() and not force:
                console.print(f"  [dim]跳过已存在: {img_path.name}[/dim]")
                results.append(shot)
                progress.advance(task)
                continue

            progress.update(task, description=f"[{label}] {visual[:30]}...")

            if not visual:
                console.print(f"  [yellow]⚠️ [{label}] 无画面描述，使用默认占位图[/yellow]")
                _create_placeholder(img_path)
                results.append(shot)
                progress.advance(task)
                continue

            # 根据选择的服务调用不同接口
            ok = False
            if provider == "siliconflow":
                ok = generate_image_siliconflow(
                    prompt=visual, output_path=img_path, api_key=api_key,
                    model=model, image_size=image_size,
                )
            else:
                ok = generate_image_pollinations(
                    prompt=visual, output_path=img_path, width=w, height=h,
                )

            if ok:
                console.print(f"  [green]✓ [{label}] → {img_path.name}[/green]")
            else:
                console.print(f"  [red]✗ [{label}] 生成失败，使用占位图[/red]")
                _create_placeholder(img_path)

            results.append(shot)
            progress.advance(task)

    # 保存分镜元数据 JSON
    meta_path = images_dir / "storyboard.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({
            "topic_id": topic_id,
            "channel": channel,
            "provider": provider,
            "model": model or "pollinations",
            "image_size": image_size,
            "shots": results,
        }, f, ensure_ascii=False, indent=2)

    console.print(f"\n[bold green]✓ 分镜图片生成完成！共 {len(results)} 张[/bold green]")
    console.print(f"  图片目录: {images_dir}")
    console.print(f"  分镜元数据: {meta_path}")
    console.print("\n[dim]下一步: 运行 synthesize_audio.py 生成分段配音[/dim]")

    return results


def _create_placeholder(path: Path) -> None:
    """生成一个黑色占位图"""
    try:
        from PIL import Image
        img = Image.new("RGB", (1920, 1080), color=(15, 15, 30))
        img.save(str(path), "JPEG", quality=85)
    except ImportError:
        minimal_jpg = (
            b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00'
            b'\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c'
            b'\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c'
            b'\x1c $.\' ",#\x1c\x1c(7),01444\x1f\'9=82<.342\x1edL\t\n\r\x0f\x0e\x12\x14'
            b'\x12\x16\x17\x15\x16\x14\x18\x17\x17\x17\x17\x16\x18\x17\x16\x16\x17'
            b'\x19\x1a\x19\x1a\x18\x1a\x1b\x1b\x1b\x1b\x1c\x1c\x1c\x1c\x1c\xff\xc0'
            b'\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00'
            b'\x01\x05\x01\x01\x01\x01\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x01'
            b'\x02\x03\x04\x05\x06\x07\x08\t\n\x0b\xff\xc4\x00\xb5\x10\x00\x02\x01'
            b'\x03\x03\x02\x04\x03\x05\x05\x04\x04\x00\x00\x01}\x01\x02\x03\x00\x04'
            b'\x11\x05\x12!1A\x06\x13Qa\x07"q\x142\x81\x91\xa1\x08#B\xb1\xc1\x15R'
            b'\xd1\xf0$3br\x82\t\n\x16\x17\x18\x19\x1a%&\'()*456789:CDEFGHIJ'
            b'STUVWXYZ\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xfb\xff\xd9'
        )
        path.write_bytes(minimal_jpg)


def main():
    parser = argparse.ArgumentParser(description="分镜图片生成 - 支持多种文生图服务")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", required=True, help="选题 ID")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER,
                        choices=["pollinations", "siliconflow"],
                        help=f"图片服务（默认: {DEFAULT_PROVIDER}，pollinations 免费无需Key）")
    parser.add_argument("--model", default="", help="模型名称（siliconflow 时有效）")
    parser.add_argument("--size", default=DEFAULT_IMAGE_SIZE, help=f"图片尺寸（默认: {DEFAULT_IMAGE_SIZE}）")
    parser.add_argument("--force", action="store_true", help="强制重新生成（覆盖已有图片）")
    args = parser.parse_args()

    config = load_config(args.channel)
    topic_id = args.topic_id.zfill(3)

    generate_images(
        channel=args.channel,
        topic_id=topic_id,
        config=config,
        provider=args.provider,
        model=args.model,
        image_size=args.size,
        force=args.force,
    )


if __name__ == "__main__":
    main()
