from __future__ import annotations

"""
TTS 配音合成器 - 将视频脚本转换为配音音频
支持 Edge-TTS（免费无需Key）/ ElevenLabs / OpenAI / Azure 四种 TTS 服务

用法:
  python pipeline/synthesize_audio.py --channel science-life --topic-id 001
  python pipeline/synthesize_audio.py --channel science-life --auto   # 自动选最高潜力 scripting 状态
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

load_dotenv()

# Windows GBK 编码修复（仅未包装时）
import sys, io
if sys.platform == "win32":
    try:
        if sys.stdout.encoding != 'utf-8':
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        if sys.stderr.encoding != 'utf-8':
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console(force_terminal=True)

ROOT = Path(__file__).parent.parent


# ──────────────────────────── 配置加载 ────────────────────────────

def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_topic(channel: str, topic_id: str) -> dict:
    """从数据库获取选题"""
    from db import get_db
    topic = get_db().get_topic(channel, topic_id)
    if not topic:
        raise ValueError(f"选题 ID {topic_id} 不存在")
    return topic


def get_next_scripting_topic(channel: str) -> dict | None:
    """获取状态为 scripting 的最高潜力选题"""
    from db import get_db
    return get_db().get_next_topic_by_status(channel, "scripting")
    if not candidates:
        return None
    return max(candidates, key=lambda t: t.get("estimated_virality", 0))


def find_script_file(channel: str, topic: dict) -> Path:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    topic_id = topic["id"]
    # 匹配 {id}_*.md 格式
    matches = list(scripts_dir.glob(f"{topic_id}_*.md"))
    if not matches:
        raise FileNotFoundError(
            f"找不到选题 {topic_id} 的脚本文件，请先运行 generate_script.py"
        )
    return matches[0]


# ──────────────────────────── 脚本解析 ────────────────────────────

SEGMENT_PATTERN = re.compile(
    r"^\[(HOOK|SEGMENT\s*\d*|CTA|B-ROLL[^\]]*)[^\]]*\]",
    re.IGNORECASE,
)
# 匹配「旁白：xxx」格式（新分镜格式）
NARRATION_LINE = re.compile(r"^旁白[：:]\s*(.+)", re.IGNORECASE)
# 匹配「画面：xxx」格式（跳过，不需要配音）
VISUAL_LINE = re.compile(r"^画面[：:]\s*", re.IGNORECASE)


def parse_script_segments(script_content: str) -> list[dict]:
    """
    解析脚本中的段落标记，返回需要转换为语音的文本列表。
    同时支持新分镜格式（「旁白：」标注）和旧格式（纯文本）。
    忽略 [B-ROLL] 段落和「画面：」行。

    返回格式：
    [
        {"label": "HOOK", "text": "...", "index": 1},
        {"label": "SEGMENT 1", "text": "...", "index": 2},
        {"label": "CTA", "text": "...", "index": 3},
    ]
    """
    parts = script_content.split("---", 1)
    body = parts[1] if len(parts) > 1 else script_content

    segments = []
    current_label = None
    current_lines = []
    seg_index = 0

    def _flush():
        nonlocal seg_index
        if current_label is None:
            return
        text = " ".join(current_lines).strip()
        # 裁剪掉意外混入的 --- 后面内容
        if " ---" in text:
            text = text.split(" ---")[0].strip()
        if text:
            seg_index += 1
            segments.append({
                "label": current_label,
                "text": text,
                "index": seg_index,
            })

    for line in body.splitlines():
        stripped = line.strip()

        # 遇到 Part 3 / Part 4 停止解析
        if re.match(r"^#+\s*Part\s*[34]", stripped, re.IGNORECASE):
            break

        match = SEGMENT_PATTERN.match(stripped)
        if match:
            _flush()
            raw_label = match.group(1).strip().upper()
            if raw_label.startswith("B-ROLL"):
                current_label = None
            else:
                # 提取完整标签（如 "SEGMENT 1"）
                full_label = stripped.lstrip("[").split("]")[0].strip()
                current_label = full_label
            current_lines = []
        elif current_label:
            # 跳过画面描述行
            if VISUAL_LINE.match(stripped):
                continue
            # 新格式：「旁白：xxx」
            nm = NARRATION_LINE.match(stripped)
            if nm:
                current_lines.append(nm.group(1).strip())
            elif stripped and not stripped.startswith("```") and not stripped.startswith("#"):
                # 旧格式：普通文本行
                current_lines.append(stripped)

    _flush()
    return segments


# ──────────────────────────── TTS 提供商 ────────────────────────────

class TTSProvider:
    def synthesize(self, text: str, output_path: Path, config: dict) -> None:
        raise NotImplementedError


class ElevenLabsTTS(TTSProvider):
    def __init__(self):
        self.api_key = os.environ.get("ELEVENLABS_API_KEY", "")
        self.base_url = "https://api.elevenlabs.io/v1"

    def synthesize(self, text: str, output_path: Path, config: dict) -> None:
        tts_cfg = config.get("tts", {})
        voice_id = tts_cfg.get("voice_id", "")
        if not voice_id:
            raise ValueError("ElevenLabs voice_id 未在 config.yaml 中配置")

        url = f"{self.base_url}/text-to-speech/{voice_id}"
        headers = {
            "xi-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "speed": tts_cfg.get("speed", 1.0),
            },
        }

        for attempt in range(3):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=60)
                if resp.status_code == 429:
                    wait = 2 ** attempt
                    console.print(f"[yellow]速率限制，等待 {wait}s 重试...[/yellow]")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                output_path.write_bytes(resp.content)
                return
            except requests.RequestException as e:
                if attempt == 2:
                    raise RuntimeError(f"ElevenLabs TTS 失败: {e}") from e
                time.sleep(2 ** attempt)


class OpenAITTS(TTSProvider):
    def synthesize(self, text: str, output_path: Path, config: dict) -> None:
        try:
            import openai
        except ImportError:
            raise ImportError("请安装 openai 包: pip install openai")

        tts_cfg = config.get("tts", {})
        client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
        voice = tts_cfg.get("voice_id", "nova")  # nova/alloy/echo/fable/onyx/shimmer
        speed = tts_cfg.get("speed", 1.0)

        for attempt in range(3):
            try:
                response = client.audio.speech.create(
                    model="tts-1-hd",
                    voice=voice,
                    input=text,
                    speed=speed,
                )
                response.stream_to_file(str(output_path))
                return
            except Exception as e:
                if attempt == 2:
                    raise RuntimeError(f"OpenAI TTS 失败: {e}") from e
                time.sleep(2 ** attempt)


class AzureTTS(TTSProvider):
    def synthesize(self, text: str, output_path: Path, config: dict) -> None:
        try:
            import azure.cognitiveservices.speech as speechsdk
        except ImportError:
            raise ImportError(
                "请安装 azure-cognitiveservices-speech: pip install azure-cognitiveservices-speech"
            )

        tts_cfg = config.get("tts", {})
        speech_key = os.environ.get("AZURE_SPEECH_KEY", "")
        speech_region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
        voice_name = tts_cfg.get("voice_id", "zh-TW-HsiaoChenNeural")

        speech_config = speechsdk.SpeechConfig(subscription=speech_key, region=speech_region)
        speech_config.speech_synthesis_voice_name = voice_name
        audio_config = speechsdk.audio.AudioOutputConfig(filename=str(output_path))

        synthesizer = speechsdk.SpeechSynthesizer(
            speech_config=speech_config, audio_config=audio_config
        )
        result = synthesizer.speak_text_async(text).get()

        if result.reason != speechsdk.ResultReason.SynthesizingAudioCompleted:
            raise RuntimeError(f"Azure TTS 失败: {result.reason}")


class EdgeTTSTTS(TTSProvider):
    """Edge-TTS：微软 Edge 浏览器内置 TTS，完全免费，无需 API Key"""
    def __init__(self):
        try:
            import edge_tts
            self.edge_tts = edge_tts
        except ImportError:
            raise ImportError(
                "请安装 edge-tts: pip install edge-tts"
            )

    def synthesize(self, text: str, output_path: Path, config: dict) -> None:
        import asyncio

        tts_cfg = config.get("tts", {})
        voice_name = tts_cfg.get("voice_id", "zh-TW-HsiaoChenNeural")
        rate = f"+{int((tts_cfg.get('speed', 1.0) - 1.0) * 100)}%"

        # Edge-TTS 是异步的，需要在新的 event loop 里跑
        async def _generate():
            communicate = self.edge_tts.Communicate(text, voice_name, rate=rate)
            await communicate.save(str(output_path))

        # 重试机制：网络不稳定时自动重试 3 次
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                try:
                    loop = asyncio.get_running_loop()
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as pool:
                        future = pool.submit(asyncio.run, _generate())
                        future.result(timeout=120)
                except RuntimeError:
                    asyncio.run(_generate())
                return  # 成功则直接返回
            except Exception as e:
                if attempt < max_retries:
                    wait_time = 2 ** attempt  # 2s, 4s
                    print(f"[!] Edge-TTS 第 {attempt}/{max_retries-1} 次失败，{wait_time}s 后重试... ({e})")
                    time.sleep(wait_time)
                else:
                    raise RuntimeError(f"Edge-TTS 重试 {max_retries} 次均失败: {e}") from e


def get_tts_provider(config: dict) -> TTSProvider:
    provider = config.get("tts", {}).get("provider", "openai").lower()
    mapping = {
        "edge-tts": EdgeTTSTTS,
        "edgetts": EdgeTTSTTS,
        "elevenlabs": ElevenLabsTTS,
        "openai": OpenAITTS,
        "azure": AzureTTS,
    }
    if provider not in mapping:
        raise ValueError(f"未知 TTS provider: {provider}，支持: {list(mapping.keys())}")
    return mapping[provider]()


# ──────────────────────────── 音频合并 ────────────────────────────

def merge_audio_segments(
    segment_files: list[Path], output_path: Path
) -> list[dict]:
    """
    用 pydub 拼接所有段落音频，返回时间轴 JSON。
    时间轴格式：[{"label": "HOOK", "start": 0.0, "end": 3.5}, ...]
    """
    try:
        from pydub import AudioSegment
    except ImportError:
        raise ImportError("请安装 pydub: pip install pydub")

    combined = AudioSegment.empty()
    timeline = []
    current_ms = 0

    for seg_file, label in segment_files:
        audio = AudioSegment.from_file(str(seg_file))
        duration_ms = len(audio)
        timeline.append({
            "label": label,
            "start": round(current_ms / 1000, 3),
            "end": round((current_ms + duration_ms) / 1000, 3),
        })
        combined += audio
        current_ms += duration_ms

    combined.export(str(output_path), format="mp3", bitrate="192k")
    return timeline


# ──────────────────────────── 状态更新 ────────────────────────────

def update_topic_status(channel: str, topic_id: str, new_status: str) -> None:
    """更新选题状态到数据库"""
    from db import get_db
    get_db().update_topic_status(channel, topic_id, new_status)


# ──────────────────────────── 主流程 ────────────────────────────

def synthesize_audio(channel: str, topic_id: str, config: dict, no_update_status: bool = False) -> Path:
    """
    核心函数：生成配音 MP3 + 时间轴 JSON + 分镜独立音频文件，返回完整音频路径。

    输出文件：
      channels/{channel}/audio/{topic_id}.mp3           ← 完整配音（合并后）
      channels/{channel}/audio/{topic_id}_timeline.json ← 时间轴（含 index / label / start / end）
      channels/{channel}/audio/{topic_id}_shots/        ← 各分镜独立音频文件
        01_HOOK.mp3
        02_SEGMENT_1.mp3
        ...
    """
    topic = load_topic(channel, topic_id)
    script_file = find_script_file(channel, topic)

    console.print(f"\n[bold cyan]📖 读取脚本: {script_file.name}[/bold cyan]")
    script_content = script_file.read_text(encoding="utf-8")

    # 解析脚本段落（支持新分镜格式 + 兼容旧格式）
    segments = parse_script_segments(script_content)
    if not segments:
        console.print("[red]❌ 未在脚本中找到任何有效段落（[HOOK]/[SEGMENT]/[CTA]）[/red]")
        sys.exit(1)

    console.print(
        f"[green]✓ 解析到 {len(segments)} 个分镜：{[s['label'] for s in segments]}[/green]"
    )

    # 准备输出目录
    audio_dir = ROOT / "channels" / channel / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    # 分镜独立音频目录
    shots_dir = audio_dir / f"{topic_id}_shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    # 获取 TTS provider
    provider_name = config.get("tts", {}).get("provider", "openai")
    console.print(f"[cyan]🎙️  TTS 提供商: [bold]{provider_name}[/bold][/cyan]")
    tts = get_tts_provider(config)

    # 分段合成
    segment_files: list[tuple[Path, str]] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("合成语音段落", total=len(segments))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)

            for seg in segments:
                idx = seg.get("index", 0)
                seg_label = seg["label"].replace(" ", "_").replace(":", "-")
                tmp_file = tmp_path / f"{topic_id}_{idx:02d}_{seg_label}.mp3"
                progress.update(task, description=f"合成: [{seg['label']}]")

                tts.synthesize(seg["text"], tmp_file, config)
                segment_files.append((tmp_file, seg["label"]))

                # 同时复制一份到分镜独立音频目录
                shot_file = shots_dir / f"{idx:02d}_{seg_label}.mp3"
                shutil.copy2(str(tmp_file), str(shot_file))

                progress.advance(task)

            # 合并所有段落
            progress.update(task, description="合并音频段落...")
            output_audio = audio_dir / f"{topic_id}.mp3"
            timeline = merge_audio_segments(segment_files, output_audio)

    # 时间轴中加入 index 字段（对应分镜编号）
    for i, item in enumerate(timeline):
        item["index"] = segments[i].get("index", i + 1) if i < len(segments) else i + 1

    # 保存时间轴 JSON
    timeline_path = audio_dir / f"{topic_id}_timeline.json"
    with open(timeline_path, "w", encoding="utf-8") as f:
        json.dump(
            {"topic_id": topic_id, "topic": topic["topic"], "timeline": timeline},
            f,
            ensure_ascii=False,
            indent=2,
        )

    total_duration = timeline[-1]["end"] if timeline else 0
    console.print(f"\n[bold green]✓ 配音合成完成！[/bold green]")
    console.print(f"  完整音频: {output_audio}")
    console.print(f"  分镜音频: {shots_dir} ({len(segments)} 个文件)")
    console.print(f"  时间轴: {timeline_path}")
    console.print(f"  总时长: {total_duration:.1f}s（约 {total_duration/60:.1f} 分钟）")

    # 更新选题状态
    if not no_update_status:
        update_topic_status(channel, topic_id, "producing")
        console.print(f"[dim]选题状态已更新: scripting → producing[/dim]")

    console.print("\n[dim]下一步: 运行 generate_images.py 生成分镜图片，再运行 compose_video.py 合成视频[/dim]")
    return output_audio


def main():
    parser = argparse.ArgumentParser(description="TTS 配音合成 - 将视频脚本转换为配音")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", help="选题 ID（不指定则自动选 scripting 状态的选题）")
    parser.add_argument("--no-update-status", action="store_true", help="完成后不更新选题状态")
    args = parser.parse_args()

    config = load_config(args.channel)

    # 确定选题
    if args.topic_id:
        topic_id = args.topic_id.zfill(3)
    else:
        topic = get_next_scripting_topic(args.channel)
        if not topic:
            console.print("[yellow]没有处于 scripting 状态的选题，请先运行 generate_script.py[/yellow]")
            sys.exit(0)
        topic_id = topic["id"]
        console.print(f"[dim]自动选择: {topic['topic']} (ID: {topic_id})[/dim]")

    synthesize_audio(args.channel, topic_id, config, args.no_update_status)


if __name__ == "__main__":
    main()
