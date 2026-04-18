"""
选题生成器 - 使用 Claude API 批量生成 YouTube 视频选题
用法: python pipeline/generate_topics.py --channel science-life --count 30
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import anthropic
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()
console = Console()

# 项目根目录
ROOT = Path(__file__).parent.parent


def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        # 使用 template 配置
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_existing_topics(channel: str) -> list[str]:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        topics_path = ROOT / "template" / "topics" / "topics.yaml"
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return [t["topic"] for t in (data.get("topics") or [])]


def load_prompt_template() -> str:
    prompt_path = ROOT / "template" / "prompts" / "generate_topics.md"
    with open(prompt_path, encoding="utf-8") as f:
        return f.read()


def generate_topics(channel: str, count: int) -> list[dict]:
    config = load_config(channel)
    existing = load_existing_topics(channel)
    template = load_prompt_template()

    # 构建频道描述
    prefs = config.get("ai", {}).get("topic_preferences", [])
    channel_description = (
        f"频道名：{config['channel']['name']}\n"
        f"定位：{config['channel']['niche']}\n"
        f"内容偏好：{', '.join(prefs)}"
    )

    # 填充 prompt 模板
    prompt = template.format(
        channel_description=channel_description,
        existing_topics="\n".join(f"- {t}" for t in existing[-20:]) if existing else "（暂无）",
        count=count,
    )

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    console.print(f"[cyan]正在为频道 [bold]{channel}[/bold] 生成 {count} 个选题...[/cyan]")

    with client.messages.stream(
        model=config.get("ai", {}).get("model", "claude-opus-4-6"),
        max_tokens=8000,
        messages=[{"role": "user", "content": prompt}],
        system="你是专业的 YouTube 科普频道选题策划。请严格按 JSON 格式输出，不要有额外文字。",
    ) as stream:
        response_text = stream.get_final_message().content[0].text

    # 解析 JSON
    try:
        # 提取 JSON 数组部分
        start = response_text.find("[")
        end = response_text.rfind("]") + 1
        topics_data = json.loads(response_text[start:end])
    except json.JSONDecodeError as e:
        console.print(f"[red]JSON 解析失败: {e}[/red]")
        console.print(response_text[:500])
        sys.exit(1)

    return topics_data


def save_topics(channel: str, new_topics: list[dict]) -> None:
    topics_dir = ROOT / "channels" / channel / "topics"
    topics_dir.mkdir(parents=True, exist_ok=True)
    topics_path = topics_dir / "topics.yaml"

    # 加载现有选题
    if topics_path.exists():
        with open(topics_path, encoding="utf-8") as f:
            existing_data = yaml.safe_load(f) or {}
    else:
        existing_data = {}

    existing_list = existing_data.get("topics") or []
    next_id = len(existing_list) + 1

    # 转换格式并添加
    for item in new_topics:
        topic_entry = {
            "id": str(next_id).zfill(3),
            "topic": item.get("topic", ""),
            "status": "pending",
            "category": item.get("category", ""),
            "estimated_virality": item.get("estimated_virality", 5),
            "hook": item.get("hook", ""),
            "keywords": item.get("search_keywords", []),
            "key_points": item.get("key_points", []),
            "created_at": datetime.now().strftime("%Y-%m-%d"),
            "published_at": "",
            "video_id": "",
            "views": 0,
        }
        existing_list.append(topic_entry)
        next_id += 1

    existing_data["topics"] = existing_list
    with open(topics_path, "w", encoding="utf-8") as f:
        yaml.dump(existing_data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)

    console.print(f"[green]已保存到: {topics_path}[/green]")


def display_topics(topics: list[dict]) -> None:
    table = Table(title="新生成的选题", show_lines=True)
    table.add_column("序号", style="dim", width=4)
    table.add_column("选题", min_width=30)
    table.add_column("分类", width=12)
    table.add_column("潜力", justify="center", width=6)
    table.add_column("钩子开头", min_width=40)

    for i, t in enumerate(topics, 1):
        virality = t.get("estimated_virality", 0)
        virality_color = "green" if virality >= 8 else "yellow" if virality >= 6 else "red"
        table.add_row(
            str(i),
            t.get("topic", ""),
            t.get("category", ""),
            f"[{virality_color}]{virality}[/{virality_color}]",
            t.get("hook", "")[:50] + "...",
        )

    console.print(table)


def main():
    parser = argparse.ArgumentParser(description="批量生成 YouTube 视频选题")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名（channels/ 下的子目录）")
    parser.add_argument("--count", "-n", type=int, default=30, help="生成选题数量（默认 30）")
    parser.add_argument("--no-save", action="store_true", help="仅预览，不保存到文件")
    args = parser.parse_args()

    topics = generate_topics(args.channel, args.count)
    display_topics(topics)

    if not args.no_save:
        save_topics(args.channel, topics)
        console.print(f"\n[bold green]✓ 成功生成并保存 {len(topics)} 个选题[/bold green]")
    else:
        console.print("\n[yellow]预览模式，未保存[/yellow]")


if __name__ == "__main__":
    main()
