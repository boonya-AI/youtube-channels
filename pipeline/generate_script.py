"""
脚本生成器 - 使用 Claude API 为选定选题生成完整视频脚本
用法: python pipeline/generate_script.py --channel science-life --topic-id 001
"""

import argparse
import os
import sys
from pathlib import Path

import anthropic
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
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    for t in data.get("topics", []):
        if t["id"] == topic_id.zfill(3):
            return t
    raise ValueError(f"选题 ID {topic_id} 不存在")


def get_next_pending_topic(channel: str) -> dict | None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    # 按潜力排序，取最高的 pending 选题
    pending = [t for t in data.get("topics", []) if t["status"] == "pending"]
    if not pending:
        return None
    return max(pending, key=lambda t: t.get("estimated_virality", 0))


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
    )

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    console.print(f"[cyan]正在生成脚本：[bold]{topic['topic']}[/bold][/cyan]")

    with console.status("[bold green]Claude 正在写作..."):
        response = client.messages.create(
            model=config.get("ai", {}).get("model", "claude-opus-4-6"),
            max_tokens=12000,
            messages=[{"role": "user", "content": prompt}],
            system=(
                "你是专业的中文（繁体）YouTube 科普频道编剧。"
                "请用繁体中文撰写，语气轻松自然，适合台湾观众。"
            ),
        )

    return response.content[0].text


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
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    for t in data.get("topics", []):
        if t["id"] == topic_id.zfill(3):
            t["status"] = new_status
            break

    with open(topics_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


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
