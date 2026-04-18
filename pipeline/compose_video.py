"""
视频合成器 - 将脚本、配音、素材、字幕、BGM 合成为完整视频
支持 Pexels / Pixabay / 本地素材三路素材源

用法:
  python pipeline/compose_video.py --channel science-life --topic-id 001
"""

import argparse
import json
import os
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent


# ──────────────────────────── 配置加载 ────────────────────────────

def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_topic(channel: str, topic_id: str) -> dict:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    for t in data.get("topics", []):
        if t["id"] == topic_id.zfill(3):
            return t
    raise ValueError(f"选题 ID {topic_id} 不存在")


def load_timeline(channel: str, topic_id: str) -> dict:
    timeline_path = ROOT / "channels" / channel / "audio" / f"{topic_id}_timeline.json"
    if not timeline_path.exists():
        raise FileNotFoundError(f"找不到时间轴文件 {timeline_path}，请先运行 synthesize_audio.py")
    with open(timeline_path, encoding="utf-8") as f:
        return json.load(f)


def get_audio_path(channel: str, topic_id: str) -> Path:
    audio_path = ROOT / "channels" / channel / "audio" / f"{topic_id}.mp3"
    if not audio_path.exists():
        raise FileNotFoundError(f"找不到音频文件 {audio_path}，请先运行 synthesize_audio.py")
    return audio_path


def find_script_file(channel: str, topic_id: str) -> Path:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    matches = list(scripts_dir.glob(f"{topic_id}_*.md"))
    if not matches:
        raise FileNotFoundError(f"找不到选题 {topic_id} 的脚本文件")
    return matches[0]


# ──────────────────────────── 脚本 B-ROLL 关键词提取 ────────────────────────────

BROLL_PATTERN = re.compile(r"\[B-ROLL[^\]]*\](.*?)(?=\[|\Z)", re.DOTALL | re.IGNORECASE)

def extract_broll_keywords(script_content: str) -> list[str]:
    """从脚本 [B-ROLL 建议] 段落提取搜索关键词"""
    keywords = []
    body = script_content.split("---", 1)[-1] if "---" in script_content else script_content

    for match in BROLL_PATTERN.finditer(body):
        text = match.group(1).strip()
        # 提取括号内的描述作为关键词
        for line in text.splitlines():
            line = line.strip("- （）()·•\u3000").strip()
            if line and len(line) > 2:
                # 取前5个字或英文单词作为关键词
                keywords.append(line[:20])

    # 去重
    seen = set()
    unique = []
    for k in keywords:
        if k not in seen:
            seen.add(k)
            unique.append(k)
    return unique or ["science", "nature", "technology"]


# ──────────────────────────── 素材搜索 ────────────────────────────

def search_pexels_videos(keyword: str, count: int = 3) -> list[str]:
    """搜索 Pexels 免版权视频，返回视频下载 URL 列表"""
    api_key = os.environ.get("PEXELS_API_KEY", "")
    if not api_key:
        return []

    # 中文关键词转为英文（简单替换常见词汇）
    en_keyword = translate_keyword_to_en(keyword)

    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={"query": en_keyword, "per_page": count, "size": "medium", "orientation": "landscape"},
            timeout=15,
        )
        resp.raise_for_status()
        videos = resp.json().get("videos", [])
        urls = []
        for v in videos:
            # 优先选 HD 文件
            files = sorted(v.get("video_files", []), key=lambda x: x.get("width", 0), reverse=True)
            for f in files:
                if f.get("width", 0) <= 1920 and f.get("file_type", "") == "video/mp4":
                    urls.append(f["link"])
                    break
        return urls
    except Exception as e:
        console.print(f"[yellow]Pexels 搜索失败 ({keyword}): {e}[/yellow]")
        return []


def search_pixabay_videos(keyword: str, count: int = 3) -> list[str]:
    """搜索 Pixabay 免版权视频，返回视频下载 URL 列表"""
    api_key = os.environ.get("PIXABAY_API_KEY", "")
    if not api_key:
        return []

    en_keyword = translate_keyword_to_en(keyword)

    try:
        resp = requests.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": api_key,
                "q": en_keyword,
                "per_page": count,
                "video_type": "film",
                "safesearch": "true",
            },
            timeout=15,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
        urls = []
        for h in hits:
            videos = h.get("videos", {})
            # 优先 large，其次 medium
            for quality in ["large", "medium", "small"]:
                url = videos.get(quality, {}).get("url", "")
                if url:
                    urls.append(url)
                    break
        return urls
    except Exception as e:
        console.print(f"[yellow]Pixabay 搜索失败 ({keyword}): {e}[/yellow]")
        return []


def search_local_videos(keyword: str, count: int = 3) -> list[Path]:
    """从本地素材库搜索视频文件"""
    stock_dir = ROOT / "shared" / "stock_footage"
    if not stock_dir.exists():
        return []
    all_videos = list(stock_dir.rglob("*.mp4")) + list(stock_dir.rglob("*.mov"))
    # 简单按文件名匹配关键词
    en_kw = translate_keyword_to_en(keyword).lower()
    matches = [v for v in all_videos if en_kw in v.stem.lower()]
    if not matches:
        # 随机选
        matches = random.sample(all_videos, min(count, len(all_videos)))
    return matches[:count]


KEYWORD_MAP = {
    "人体": "human body", "大脑": "brain", "睡眠": "sleep", "眼睛": "eye",
    "心理": "psychology", "行为": "behavior", "动物": "animal", "植物": "plant",
    "宇宙": "universe", "星球": "planet", "科学": "science", "实验": "experiment",
    "食物": "food", "营养": "nutrition", "进化": "evolution", "历史": "history",
    "自然": "nature", "水": "water", "火": "fire", "光": "light",
    "细胞": "cell", "基因": "DNA", "医学": "medicine", "运动": "sports",
    "技术": "technology", "机器": "machine", "太空": "space", "海洋": "ocean",
}

def translate_keyword_to_en(keyword: str) -> str:
    """将中文关键词翻译为英文（用于 API 搜索）"""
    for zh, en in KEYWORD_MAP.items():
        if zh in keyword:
            return en
    # 如果没有匹配，返回 "science nature" 作为默认
    if re.search(r"[\u4e00-\u9fff]", keyword):
        return "science nature"
    return keyword


def download_video(url: str, dest: Path) -> bool:
    """下载视频文件到本地，返回是否成功"""
    try:
        with requests.get(url, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    f.write(chunk)
        return True
    except Exception as e:
        console.print(f"[yellow]下载失败: {e}[/yellow]")
        return False


def collect_footage(keywords: list[str], config: dict, tmp_dir: Path, count_per_kw: int = 2) -> list[Path]:
    """
    按优先级从多源收集视频素材，返回本地视频文件路径列表
    优先顺序由 config.video.footage_sources 决定
    """
    sources = config.get("video", {}).get("footage_sources", [{"type": "pexels"}, {"type": "pixabay"}])
    collected = []

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("搜索视频素材...", total=None)

        for keyword in keywords[:5]:  # 最多处理5个关键词
            for source in sources:
                src_type = source.get("type", "pexels")

                if src_type == "pexels":
                    progress.update(task, description=f"Pexels 搜索: {keyword}")
                    urls = search_pexels_videos(keyword, count_per_kw)
                    for i, url in enumerate(urls):
                        dest = tmp_dir / f"pexels_{keyword[:8]}_{i}.mp4"
                        if download_video(url, dest):
                            collected.append(dest)

                elif src_type == "pixabay":
                    progress.update(task, description=f"Pixabay 搜索: {keyword}")
                    urls = search_pixabay_videos(keyword, count_per_kw)
                    for i, url in enumerate(urls):
                        dest = tmp_dir / f"pixabay_{keyword[:8]}_{i}.mp4"
                        if download_video(url, dest):
                            collected.append(dest)

                elif src_type == "local":
                    progress.update(task, description=f"本地素材: {keyword}")
                    local_files = search_local_videos(keyword, count_per_kw)
                    collected.extend(local_files)

            if len(collected) >= 10:
                break

    console.print(f"[green]✓ 收集到 {len(collected)} 个素材片段[/green]")
    return collected


# ──────────────────────────── 视频合成 ────────────────────────────

def check_ffmpeg():
    """检查 FFmpeg 是否可用"""
    if shutil.which("ffmpeg") is None:
        console.print(
            "[bold red]❌ 未找到 FFmpeg！[/bold red]\n"
            "请安装 FFmpeg 并加入 PATH：\n"
            "  Windows: https://ffmpeg.org/download.html\n"
            "  或使用 scoop: scoop install ffmpeg\n"
            "  或使用 winget: winget install FFmpeg"
        )
        sys.exit(1)


def get_audio_duration(audio_path: Path) -> float:
    """获取音频时长（秒）"""
    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_file(str(audio_path))
        return len(audio) / 1000.0
    except Exception:
        # 备用方案：用 moviepy
        try:
            from moviepy.editor import AudioFileClip
            clip = AudioFileClip(str(audio_path))
            dur = clip.duration
            clip.close()
            return dur
        except Exception:
            return 300.0  # 默认5分钟


def compose_video(
    channel: str,
    topic_id: str,
    config: dict,
    topic: dict,
    footage_files: list[Path],
    audio_path: Path,
    timeline: dict,
    output_path: Path,
    thumbnail_path: Path,
) -> None:
    """使用 moviepy 合成最终视频"""
    try:
        from moviepy.editor import (
            VideoFileClip, AudioFileClip, TextClip, CompositeVideoClip,
            concatenate_videoclips, ColorClip
        )
        from PIL import Image, ImageDraw, ImageFont
        import numpy as np
    except ImportError as e:
        console.print(f"[red]缺少依赖: {e}\n请运行: pip install moviepy pillow[/red]")
        sys.exit(1)

    vid_cfg = config.get("video", {})
    sub_cfg = vid_cfg.get("subtitles", {})
    bgm_cfg = vid_cfg.get("bgm", {})

    resolution = vid_cfg.get("resolution", "1920x1080")
    w, h = map(int, resolution.split("x"))
    fps = vid_cfg.get("fps", 30)
    audio_duration = get_audio_duration(audio_path)

    console.print(f"[cyan]🎬 视频分辨率: {resolution}, 目标时长: {audio_duration:.1f}s[/cyan]")

    # ── 1. 背景视频轨道 ──
    console.print("[dim]构建背景视频轨道...[/dim]")
    bg_clips = []

    if footage_files:
        for f in footage_files:
            try:
                clip = VideoFileClip(str(f)).without_audio()
                # 缩放到目标分辨率
                clip = clip.resize((w, h))
                bg_clips.append(clip)
            except Exception as e:
                console.print(f"[yellow]跳过损坏素材 {f.name}: {e}[/yellow]")
    
    if not bg_clips:
        # 无素材时使用渐变色背景
        console.print("[yellow]⚠️  无可用素材，使用纯色背景[/yellow]")
        bg_clips = [ColorClip(size=(w, h), color=(20, 20, 40), duration=audio_duration)]

    # 循环背景素材直到覆盖音频时长
    total_bg_duration = sum(c.duration for c in bg_clips)
    if total_bg_duration < audio_duration:
        repeat_times = int(audio_duration / total_bg_duration) + 2
        bg_clips = bg_clips * repeat_times

    background = concatenate_videoclips(bg_clips).subclip(0, audio_duration)

    # ── 2. 字幕层 ──
    subtitle_clips = []
    if sub_cfg.get("enabled", True):
        console.print("[dim]渲染字幕层...[/dim]")
        font_color = sub_cfg.get("color", "#FFFFFF")
        font_size = sub_cfg.get("font_size", 52)
        outline_color = sub_cfg.get("outline_color", "#000000")
        position = sub_cfg.get("position", "bottom")

        timeline_items = timeline.get("timeline", [])
        for item in timeline_items:
            label = item["label"]
            start = item["start"]
            end = item["end"]
            # 从脚本中获取对应文本（字幕每10秒一句，简化处理）
            # 实际生产中可以接 Whisper 或精细时间戳
            duration = end - start
            if duration < 0.5:
                continue

            # 用段落标签作为字幕标识（实际可接精细字幕）
            caption = f"[{label}]"
            try:
                txt_clip = (
                    TextClip(
                        caption,
                        fontsize=font_size,
                        color=font_color,
                        stroke_color=outline_color,
                        stroke_width=2,
                        method="caption",
                        size=(w - 100, None),
                    )
                    .set_start(start)
                    .set_duration(duration)
                )
                y_pos = h - 150 if position == "bottom" else h // 2
                txt_clip = txt_clip.set_position(("center", y_pos))
                subtitle_clips.append(txt_clip)
            except Exception as e:
                console.print(f"[yellow]字幕渲染跳过 ({label}): {e}[/yellow]")

    # ── 3. 配音 ──
    console.print("[dim]加载配音轨道...[/dim]")
    voiceover = AudioFileClip(str(audio_path))

    # ── 4. BGM ──
    final_audio = voiceover
    if bgm_cfg.get("enabled", True):
        bgm_dir = ROOT / bgm_cfg.get("source", "shared/music")
        bgm_files = list(bgm_dir.glob("*.mp3")) + list(bgm_dir.glob("*.wav")) if bgm_dir.exists() else []
        if bgm_files:
            try:
                from moviepy.editor import AudioFileClip as AFC
                from moviepy.audio.AudioClip import CompositeAudioClip
                bgm_file = random.choice(bgm_files)
                bgm_clip = AFC(str(bgm_file)).volumex(bgm_cfg.get("volume", 0.08))
                # 循环 BGM 到音频时长
                if bgm_clip.duration < audio_duration:
                    loops = int(audio_duration / bgm_clip.duration) + 1
                    from moviepy.audio.AudioClip import concatenate_audioclips
                    bgm_clip = concatenate_audioclips([bgm_clip] * loops)
                bgm_clip = bgm_clip.subclip(0, audio_duration)
                final_audio = CompositeAudioClip([voiceover, bgm_clip])
                console.print(f"[green]✓ BGM: {bgm_file.name}[/green]")
            except Exception as e:
                console.print(f"[yellow]BGM 加载失败，跳过: {e}[/yellow]")

    # ── 5. 合成 ──
    console.print("[dim]合成最终视频...[/dim]")
    all_clips = [background] + subtitle_clips
    final_video = CompositeVideoClip(all_clips).set_audio(final_audio)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    console.print(f"[cyan]🎞️  导出 MP4: {output_path}[/cyan]")

    final_video.write_videofile(
        str(output_path),
        fps=fps,
        codec="libx264",
        audio_codec="aac",
        threads=4,
        preset="medium",
        logger=None,  # 关闭 moviepy 默认进度条
    )

    # ── 6. 关闭资源 ──
    final_video.close()
    for c in bg_clips:
        try:
            c.close()
        except Exception:
            pass

    # ── 7. 生成缩略图 ──
    generate_thumbnail(output_path, thumbnail_path, topic, config)

    console.print(f"[bold green]✓ 视频合成完成: {output_path}[/bold green]")
    console.print(f"  缩略图: {thumbnail_path}")


def generate_thumbnail(video_path: Path, thumbnail_path: Path, topic: dict, config: dict) -> None:
    """从视频截取关键帧并叠加标题文字生成缩略图"""
    try:
        from moviepy.editor import VideoFileClip
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return

    try:
        # 截取视频 10% 处的帧
        clip = VideoFileClip(str(video_path))
        frame_time = clip.duration * 0.1
        frame = clip.get_frame(frame_time)
        clip.close()

        img = Image.fromarray(frame)
        img = img.resize((1280, 720))

        # 叠加半透明黑色底部渐变
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for i in range(200):
            alpha = int(180 * (i / 200))
            draw.rectangle([(0, 720 - 200 + i), (1280, 720 - 200 + i + 1)], fill=(0, 0, 0, alpha))

        img = img.convert("RGBA")
        img = Image.alpha_composite(img, overlay)
        img = img.convert("RGB")

        # 写入标题文字
        draw = ImageDraw.Draw(img)
        title = topic.get("topic", "")[:20]
        try:
            font_path = ROOT / "shared" / "fonts" / "NotoSansCJK-Bold.ttf"
            if font_path.exists():
                font = ImageFont.truetype(str(font_path), 60)
            else:
                font = ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()

        # 文字描边
        for dx, dy in [(-2, -2), (2, -2), (-2, 2), (2, 2)]:
            draw.text((60 + dx, 620 + dy), title, font=font, fill=(0, 0, 0))
        draw.text((60, 620), title, font=font, fill=(255, 255, 255))

        thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(thumbnail_path), "JPEG", quality=90)
    except Exception as e:
        console.print(f"[yellow]缩略图生成失败（不影响主流程）: {e}[/yellow]")


# ──────────────────────────── 状态更新 ────────────────────────────

def update_topic_status(channel: str, topic_id: str, new_status: str) -> None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    for t in data.get("topics", []):
        if t["id"] == topic_id.zfill(3):
            t["status"] = new_status
            break
    with open(topics_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


# ──────────────────────────── 主流程 ────────────────────────────

def run_compose(channel: str, topic_id: str, config: dict, no_update_status: bool = False) -> Path:
    """核心函数：搜索素材 → 合成视频 → 生成缩略图，返回视频路径"""
    check_ffmpeg()

    topic = load_topic(channel, topic_id)
    timeline_data = load_timeline(channel, topic_id)
    audio_path = get_audio_path(channel, topic_id)
    script_file = find_script_file(channel, topic_id)
    script_content = script_file.read_text(encoding="utf-8")

    console.print(f"\n[bold cyan]🎬 开始合成视频: {topic['topic']}[/bold cyan]")

    # 提取 B-ROLL 关键词
    keywords = extract_broll_keywords(script_content)
    console.print(f"[dim]B-ROLL 关键词: {keywords[:5]}[/dim]")

    videos_dir = ROOT / "channels" / channel / "videos"
    videos_dir.mkdir(parents=True, exist_ok=True)
    output_path = videos_dir / f"{topic_id}.mp4"
    thumbnail_path = videos_dir / f"{topic_id}_thumb.jpg"

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        footage_files = collect_footage(keywords, config, tmp_path)

        compose_video(
            channel=channel,
            topic_id=topic_id,
            config=config,
            topic=topic,
            footage_files=footage_files,
            audio_path=audio_path,
            timeline=timeline_data,
            output_path=output_path,
            thumbnail_path=thumbnail_path,
        )

    if not no_update_status:
        update_topic_status(channel, topic_id, "scheduled")
        console.print("[dim]选题状态已更新: producing → scheduled[/dim]")

    console.print("\n[dim]下一步: 运行 upload.py 上传到 YouTube[/dim]")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="视频合成 - 将脚本/配音/素材合成为 MP4")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", required=True, help="选题 ID")
    parser.add_argument("--no-update-status", action="store_true", help="完成后不更新选题状态")
    args = parser.parse_args()

    config = load_config(args.channel)
    run_compose(args.channel, args.topic_id.zfill(3), config, args.no_update_status)


if __name__ == "__main__":
    main()
