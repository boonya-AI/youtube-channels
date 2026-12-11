from __future__ import annotations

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
    """从数据库获取已有选题标题（用于去重）"""
    from db import get_db
    return get_db().get_existing_topic_names(channel)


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

    # ═══ 数据闭环：注入策略 Agent 的分析结论（P1-3 Strategy Agent）═══
    strategy_file = ROOT / "channels" / channel / "analytics" / "strategy.json"
    if strategy_file.exists():
        try:
            import json as _json
            strategy = _json.loads(strategy_file.read_text(encoding="utf-8"))
            top_cats = [c["category"] for c in strategy.get("q1_best_categories", [])[:2]
                        if c.get("category") and c["category"] != "未分类"]
            keywords = strategy.get("q4_top_keywords", [])[:8]
            if top_cats or keywords:
                channel_description += (
                    "\n数据策略建议（根据历史表现，优先采用）："
                    f"\n- 高表现选题分类：{', '.join(top_cats) if top_cats else '暂无'}"
                    f"\n- 高潜力关键词：{', '.join(keywords) if keywords else '暂无'}"
                )
                console.print("[dim]已注入数据策略建议（strategy.json）[/dim]")
        except Exception:
            pass  # 策略文件损坏不影响选题生成

    # 填充 prompt 模板（用手动替换，避免 JSON 里的花括号被 .format() 误解析）
    existing_str = "\n".join(f"- {t}" for t in existing[-20:]) if existing else "（暂无）"
    prompt = (
        template
        .replace("{channel_description}", channel_description)
        .replace("{existing_topics}", existing_str)
        .replace("{count}", str(count))
    )

    # 使用 LLM Provider 抽象层（支持多模型）
    from llm_provider import get_llm_provider
    provider = get_llm_provider(config)

    console.print(f"[cyan]正在为频道 [bold]{channel}[/bold] 生成 {count} 个选题...[/cyan]")

    system_prompt = "你是专业的 YouTube 科普频道选题策划。请严格按 JSON 格式输出，不要有额外文字。"
    topics_data = provider.chat_json(prompt, system_prompt, config, max_tokens=8000)

    return topics_data


def save_topics(channel: str, new_topics: list[dict]) -> None:
    """保存新选题到数据库"""
    from db import get_db
    db = get_db()

    # 为新选题分配 ID
    next_id = int(db.get_next_topic_id(channel))
    for item in new_topics:
        item["id"] = str(next_id).zfill(3)
        item["status"] = "pending"
        item["category"] = item.get("category", "")
        item["estimated_virality"] = item.get("estimated_virality", 5)
        item["hook"] = item.get("hook", "")
        item["keywords"] = item.get("search_keywords", [])
        item["key_points"] = item.get("key_points", [])
        item["created_at"] = datetime.now().strftime("%Y-%m-%d")
        item["published_at"] = ""
        item["video_id"] = ""
        item["views"] = 0
        next_id += 1

    inserted = db.add_topics(channel, new_topics)
    console.print(f"[green]已保存 {inserted} 个新选题到数据库[/green]")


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
