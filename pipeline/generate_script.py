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

    try:
        with console.status("[bold green]AI 正在写作..."):
            system_prompt = (
                "你是专业的中文（繁体）YouTube 科普频道编剧。"
                "请用繁体中文撰写，语气轻松自然，适合台湾观众。"
            )
            response_text = provider.chat(prompt, system_prompt, config, max_tokens=12000)
        if not response_text or not response_text.strip():
            raise ValueError("LLM 返回空内容")
        return response_text
    except Exception as e:
        # 确定性降级：外部 LLM 不可用（key 失效/欠费/网络）时，
        # 用选题自带素材生成结构完整的脚本，保证能力建设期流水线不被卡死。
        # 降级脚本会被质量门禁标记 scores_source=fallback，提醒人工复核。
        console.print(f"[yellow]⚠ LLM 不可用（{str(e)[:80]}），启用确定性脚本降级[/yellow]")
        return _fallback_script(topic, config)


def _fallback_script(topic: dict, config: dict) -> str:
    """
    基于选题 key_points 生成结构完整的分镜脚本（不依赖任何外部 API）。
    输出格式与 parse_storyboard / synthesize_audio 完全兼容：
      **[SEGMENT n - mm:ss-mm:ss]** + **旁白：** + **畫面：**
    """
    title = topic["topic"]
    hook = topic.get("hook", "") or f"你有沒有想过，{title}？"
    points = [p for p in topic.get("key_points", []) if p]
    if not points:
        points = [f"關於「{title}」的科學原理", "這個現象背後有趣的成因", "科學家最新的研究發現"]
    keywords = topic.get("keywords", [])

    # 视觉 prompt：用英文关键词拼装，即使占位图也能保证分镜不为空
    kw_en = ", ".join(keywords[:3]) if keywords else "science, documentary, educational"
    visuals = [
        f"Cinematic wide shot illustrating {title}, dramatic lighting, documentary style, {kw_en}",
        f"Close-up scientific visualization of {points[0]}, high detail, blue tones, {kw_en}",
        f"Animated diagram showing {points[min(1, len(points)-1)]}, clean educational style, {kw_en}",
        f"Split screen comparison and data visualization about {title}, modern infographic, {kw_en}",
        "Host smiling in a cozy studio with science graphics on the wall, warm inviting lighting, subscribe call to action",
    ]

    # 时间段分配（HOOK 15s + 4 段 + CTA，符合 target_duration_min 默认 5 分钟内的节奏）
    seg_titles = ["HOOK - 0:00-0:15", "SEGMENT 1 - 0:15-1:15",
                  "SEGMENT 2 - 1:15-2:15", "SEGMENT 3 - 2:15-3:15",
                  "CTA - 3:15-3:30"]
    narrations = [
        f"{hook} 今天，我們就來聊聊——{title}。",
        f"首先要從這一點說起：{points[0]}。這聽起來簡單，但背後藏著不少學問。",
        f"接下來更有趣：{points[min(1, len(points)-1)]}。科學家為此做了不少研究，結論可能會顛覆你的想像。",
        (f"最後別忘了：{points[min(2, len(points)-1)]}。" if len(points) > 2
         else f"總結一下：{title}，其實比你想像的更精彩。")
        + "  science 的魅力，就在於把日常變成驚喜。",
        f"如果這支影片讓你學到新東西，記得按讚、訂閱並開啟小鈴鐺。我們下次見！",
    ]

    lines = [
        f"# {title}", "",
        f"**ID**: {topic['id']}  ",
        f"**分类**: {topic.get('category', '')}  ",
        f"**生成方式**: 确定性降级（LLM 不可用）  ", "",
        "---", "",
        "### Part 1: 优化后的标题（备选）", "",
        f"1. **{title}？科學家給出答案**",
        f"2. **你以為你懂{title}？真相出乎意料**", "",
        "---", "",
        "### Part 2: 完整分镜脚本", "",
    ]
    for i, (seg, nar, vis) in enumerate(zip(seg_titles, narrations, visuals)):
        lines += [f"**[{seg}]**", f"**旁白：** {nar}", f"**畫面：** {vis}", ""]
    lines += [
        "---", "",
        "### Part 3: YouTube 描述（含 SEO）", "",
        f"你知道{title}的真正原因嗎？這支影片用三分鐘講清楚。", "",
        "---", "",
        "### Part 4: 标签", "",
        ", ".join(keywords + ["科學", "科普", "知識", "繁體中文"]), "",
    ]
    return "\n".join(lines)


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
