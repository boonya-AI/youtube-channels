"""
TTS 配音合成器 - 将视频脚本转换为配音音频
支持 ElevenLabs / OpenAI / Azure 三种 TTS 服务，通过 config.yaml 切换

用法:
  python pipeline/synthesize_audio.py --channel science-life --topic-id 001
  python pipeline/synthesize_audio.py --channel science-life --auto   # 自动选最高潜力 scripting 状态
"""

import argparse
import json
import os
import re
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


def get_next_scripting_topic(channel: str) -> dict | None:
    """获取状态为 scripting 的最高潜力选题"""
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return None
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    candidates = [t for t in data.get("topics", []) if t["status"] == "scripting"]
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
    r"\[(HOOK|SEGMENT\s*\d*|CTA|B-ROLL[^\]]*)\s*-?\s*[^\]]*\]",
    re.IGNORECASE,
)

def parse_script_segments(script_content: str) -> list[dict]:
    """
    解析脚本中的段落标记，返回需要转换为语音的文本列表。
    忽略 [B-ROLL 建议] 段落（不需要配音）。

    返回格式：
    [
        {"label": "HOOK", "text": "..."},
        {"label": "SEGMENT 1", "text": "..."},
        {"label": "CTA", "text": "..."},
    ]
    """
    # 跳过脚本文件头部（标题、元数据、---分隔线之前的内容）
    # 找到第一个 --- 之后的内容开始解析
    parts = script_content.split("---", 1)
    body = parts[1] if len(parts) > 1 else script_content

    segments = []
    current_label = None
    current_lines = []

    for line in body.splitlines():
        match = SEGMENT_PATTERN.match(line.strip())
        if match:
            # 保存上一个段落
            if current_label is not None:
                text = " ".join(current_lines).strip()
                if text:
                    segments.append({"label": current_label, "text": text})
            raw_label = match.group(1).strip().upper()
            # 跳过 B-ROLL 段落
            if raw_label.startswith("B-ROLL"):
                current_label = None
            else:
                current_label = raw_label
            current_lines = []
        else:
            # 过滤空行、代码块标记
            stripped = line.strip()
            if stripped and not stripped.startswith("```") and current_label:
                current_lines.append(stripped)

    # 保存最后一个段落
    if current_label and current_lines:
        text = " ".join(current_lines).strip()
        if text:
            segments.append({"label": current_label, "text": text})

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


def get_tts_provider(config: dict) -> TTSProvider:
    provider = config.get("tts", {}).get("provider", "openai").lower()
    mapping = {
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

def synthesize_audio(channel: str, topic_id: str, config: dict, no_update_status: bool = False) -> Path:
    """核心函数：生成配音 MP3 + 时间轴 JSON，返回音频文件路径"""
    topic = load_topic(channel, topic_id)
    script_file = find_script_file(channel, topic)

    console.print(f"\n[bold cyan]📖 读取脚本: {script_file.name}[/bold cyan]")
    script_content = script_file.read_text(encoding="utf-8")

    # 解析脚本段落
    segments = parse_script_segments(script_content)
    if not segments:
        console.print("[red]❌ 未在脚本中找到任何有效段落（[HOOK]/[SEGMENT]/[CTA]）[/red]")
        sys.exit(1)

    console.print(f"[green]✓ 解析到 {len(segments)} 个段落：{[s['label'] for s in segments]}[/green]")

    # 准备输出目录
    audio_dir = ROOT / "channels" / channel / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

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

            for i, seg in enumerate(segments):
                seg_label = seg["label"].replace(" ", "_")
                seg_file = tmp_path / f"{topic_id}_{i:02d}_{seg_label}.mp3"
                progress.update(task, description=f"合成: [{seg['label']}]")

                tts.synthesize(seg["text"], seg_file, config)
                segment_files.append((seg_file, seg["label"]))
                progress.advance(task)

            # 合并所有段落
            progress.update(task, description="合并音频段落...")
            output_audio = audio_dir / f"{topic_id}.mp3"
            timeline = merge_audio_segments(segment_files, output_audio)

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
    console.print(f"  音频: {output_audio}")
    console.print(f"  时间轴: {timeline_path}")
    console.print(f"  总时长: {total_duration:.1f}s（约 {total_duration/60:.1f} 分钟）")

    # 更新选题状态
    if not no_update_status:
        update_topic_status(channel, topic_id, "producing")
        console.print(f"[dim]选题状态已更新: scripting → producing[/dim]")

    console.print("\n[dim]下一步: 运行 compose_video.py 合成视频[/dim]")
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
