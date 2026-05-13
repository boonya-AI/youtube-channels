from __future__ import annotations

"""
脚本生成器 - 使用 Claude API 为选定选题生成完整视频脚本
用法: python pipeline/generate_script.py --channel science-life --topic-id 001
"""

import argparse
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent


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


def get_next_pending_topic(channel: str) -> dict | None:
    """获取潜力最高的 pending 选题"""
    from db import get_db
    return get_db().get_next_topic_by_status(channel, "pending")


def generate_script(channel: str, topic: dict, config: dict) -> str:
    prompt_path = ROOT / "template" / "prompts" / "generate_script.md"
    with open(prompt_path, encoding="utf-8") as f:
        template = f.read()

    content_cfg = config.get("content", {})
    duration = content_cfg.get("target_duration_min", 5)
    words_per_min = config.get("ai", {}).get("script_style", {}).get("word_count_per_minute", 180)

    # 构建选题要点列表
    key_points_text = "\n".join(f"- {p}" for p in topic.get("key_points", []))

    prompt = template.format(
        channel_name=config["channel"]["name"],
        duration_minutes=duration,
        word_count=duration * words_per_min,
        format_type=content_cfg.get("video_format", "landscape"),
        title_draft=topic["topic"],
        topic=topic["topic"],
        hook=topic.get("hook", ""),
        key_points=key_points_text or "（根据选题自由发挥）",
        segment_title="",  # 占位符，实际由 LLM 自行填充
    )

    # 使用 LLM Provider 抽象层（支持多模型）
    from llm_provider import get_llm_provider
    provider = get_llm_provider(config)

    console.print(f"[cyan]正在生成脚本：[bold]{topic['topic']}[/bold][/cyan]")

    with console.status("[bold green]AI 正在写作..."):
        system_prompt = (
            "你是专业的中文（繁体）YouTube 科普频道编剧。"
            "请用繁体中文撰写，语气轻松自然，适合台湾观众。"
        )
        response_text = provider.chat(prompt, system_prompt, config, max_tokens=12000)

    return response_text


def save_script(channel: str, topic: dict, script_content: str) -> Path:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)

    # 清理文件名
    safe_name = topic["topic"][:30].replace("/", "-").replace("\\", "-")
    filename = f"{topic['id']}_{safe_name}.md"
    script_path = scripts_dir / filename

    with open(script_path, "w", encoding="utf-8") as f:
        f.write(f"# {topic['topic']}\n\n")
        f.write(f"**ID**: {topic['id']}  \n")
        f.write(f"**分类**: {topic.get('category', '')}  \n")
        f.write(f"**关键词**: {', '.join(topic.get('keywords', []))}  \n\n")
        f.write("---\n\n")
        f.write(script_content)

    return script_path


def update_topic_status(channel: str, topic_id: str, new_status: str) -> None:
    """更新选题状态到数据库"""
    from db import get_db
    get_db().update_topic_status(channel, topic_id, new_status)


def main():
    parser = argparse.ArgumentParser(description="生成视频脚本")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", help="选题 ID（不指定则自动选潜力最高的 pending 选题）")
    parser.add_argument("--no-update-status", action="store_true", help="生成后不更新选题状态")
    args = parser.parse_args()

    config = load_config(args.channel)

    # 加载选题
    if args.topic_id:
        topic = load_topic(args.channel, args.topic_id)
    else:
        topic = get_next_pending_topic(args.channel)
        if not topic:
            console.print("[yellow]没有待处理的选题，请先运行 generate_topics.py[/yellow]")
            sys.exit(0)
        console.print(f"[dim]自动选择最高潜力选题: {topic['topic']} (潜力: {topic.get('estimated_virality')})[/dim]")

    # 生成脚本
    script = generate_script(args.channel, topic, config)
    script_path = save_script(args.channel, topic, script)

    # 更新状态
    if not args.no_update_status:
        update_topic_status(args.channel, topic["id"], "scripting")

    console.print(f"\n[bold green]✓ 脚本已保存: {script_path}[/bold green]")
    console.print("\n[dim]下一步: 检查脚本后运行 synthesize_audio.py 生成配音[/dim]")


if __name__ == "__main__":
    main()
