"""
每日自动化入口 - 分步执行 YouTube 视频生产全流水线
每步执行前等待用户确认，支持断点续跑

完整流程:
  Step 1: 检查选题 / 生成新选题
  Step 2: 生成视频脚本
  Step 3: TTS 配音合成
  Step 4: 视频合成
  Step 5: 上传到 YouTube
  Step 6: 数据追踪（拉取昨日数据）

用法:
  python pipeline/run_daily.py --channel science-life
  python pipeline/run_daily.py --channel science-life --step 3   # 从第3步开始
  python pipeline/run_daily.py --channel science-life --topic-id 001  # 指定选题
  python pipeline/run_daily.py --channel science-life --yes      # 全部自动确认（CI 模式）
"""

import argparse
import sys
import traceback
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.table import Table

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent

# 步骤定义
STEPS = [
    {"id": 1, "name": "检查/生成选题",     "emoji": "💡", "key": "topics"},
    {"id": 2, "name": "生成视频脚本",       "emoji": "📝", "key": "script"},
    {"id": 3, "name": "TTS 配音合成",       "emoji": "🎙️", "key": "audio"},
    {"id": 4, "name": "视频合成",           "emoji": "🎬", "key": "video"},
    {"id": 5, "name": "上传到 YouTube",     "emoji": "⬆️",  "key": "upload"},
    {"id": 6, "name": "数据追踪",           "emoji": "📊", "key": "analytics"},
]


# ──────────────────────────── 工具函数 ────────────────────────────

def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_pending_topic(channel: str) -> dict | None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return None
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    pending = [t for t in data.get("topics", []) if t["status"] == "pending"]
    if not pending:
        return None
    return max(pending, key=lambda t: t.get("estimated_virality", 0))


def get_scripting_topic(channel: str) -> dict | None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return None
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    scripting = [t for t in data.get("topics", []) if t["status"] == "scripting"]
    if not scripting:
        return None
    return max(scripting, key=lambda t: t.get("estimated_virality", 0))


def get_producing_topic(channel: str) -> dict | None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return None
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    producing = [t for t in data.get("topics", []) if t["status"] == "producing"]
    if not producing:
        return None
    return max(producing, key=lambda t: t.get("estimated_virality", 0))


def get_scheduled_topic(channel: str) -> dict | None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return None
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    scheduled = [t for t in data.get("topics", []) if t["status"] == "scheduled"]
    if not scheduled:
        return None
    return max(scheduled, key=lambda t: t.get("estimated_virality", 0))


def print_header(channel: str, config: dict) -> None:
    channel_name = config.get("channel", {}).get("name", channel)
    console.print(Panel(
        f"[bold cyan]YouTube 频道自动化生产系统[/bold cyan]\n"
        f"频道: [bold]{channel_name}[/bold]  (@{config.get('channel', {}).get('handle', channel)})\n"
        f"赛道: {config.get('channel', {}).get('niche', '')}",
        title="🎬 Run Daily",
        border_style="cyan",
    ))


def print_step_banner(step: dict, current: bool = True) -> None:
    style = "bold green" if current else "dim"
    console.print(Rule(
        f"{step['emoji']}  Step {step['id']}: {step['name']}",
        style=style,
    ))


def confirm_step(step: dict, auto_yes: bool = False) -> bool:
    """在执行步骤前请用户确认"""
    if auto_yes:
        console.print(f"[dim]--yes 模式，自动确认步骤 {step['id']}[/dim]")
        return True
    return Confirm.ask(
        f"\n[cyan]▶ 执行 Step {step['id']}: {step['emoji']} {step['name']}？[/cyan]",
        default=True,
    )


def print_step_result(success: bool, message: str = "") -> None:
    if success:
        console.print(f"[bold green]✓ 完成[/bold green]" + (f"  {message}" if message else ""))
    else:
        console.print(f"[bold red]✗ 失败[/bold red]" + (f"  {message}" if message else ""))


def show_progress_summary(channel: str) -> None:
    """展示当前选题的进度状态"""
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    topics = data.get("topics", [])

    status_counts = {}
    for t in topics:
        s = t.get("status", "unknown")
        status_counts[s] = status_counts.get(s, 0) + 1

    table = Table(title="选题库状态", show_header=True, header_style="bold")
    table.add_column("状态", width=12)
    table.add_column("数量", justify="center", width=6)
    table.add_column("说明")

    status_info = {
        "pending":    ("⏳ pending",    "待制作"),
        "scripting":  ("📝 scripting",  "脚本生成中"),
        "producing":  ("🎬 producing",  "视频制作中"),
        "scheduled":  ("📅 scheduled",  "待上传"),
        "published":  ("✅ published",  "已发布"),
        "archived":   ("📦 archived",   "已归档"),
    }
    for status, count in sorted(status_counts.items()):
        label, desc = status_info.get(status, (status, ""))
        table.add_row(label, str(count), desc)

    console.print(table)


# ──────────────────────────── 各步骤执行函数 ────────────────────────────

def step_topics(channel: str, config: dict, topic_id_override: str | None, auto_yes: bool) -> str | None:
    """Step 1: 检查选题库，不足时生成新选题"""
    pending = get_pending_topic(channel)
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"

    if topics_path.exists():
        with open(topics_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        all_topics = data.get("topics", [])
        pending_count = sum(1 for t in all_topics if t.get("status") == "pending")
        console.print(f"[dim]当前 pending 选题数: {pending_count}[/dim]")

        if pending_count < 5:
            console.print(f"[yellow]⚠️  pending 选题不足（{pending_count} 个），建议补充[/yellow]")
            should_gen = auto_yes or Confirm.ask("是否现在生成新选题？", default=True)
            if should_gen:
                count = int(Prompt.ask("生成数量", default="30")) if not auto_yes else 30
                try:
                    sys.path.insert(0, str(ROOT / "pipeline"))
                    from generate_topics import generate_topics, save_topics, display_topics
                    new_topics = generate_topics(channel, count)
                    display_topics(new_topics)
                    save_topics(channel, new_topics)
                    console.print(f"[green]✓ 已生成并保存 {len(new_topics)} 个选题[/green]")
                except Exception as e:
                    console.print(f"[red]选题生成失败: {e}[/red]")
                    return None

    # 确定本次要处理的选题
    if topic_id_override:
        return topic_id_override.zfill(3)

    best = get_pending_topic(channel)
    if not best:
        console.print("[yellow]没有 pending 选题，请先生成选题[/yellow]")
        return None

    console.print(f"\n[cyan]推荐选题: [bold]{best['topic']}[/bold]（潜力: {best.get('estimated_virality')}）[/cyan]")
    if not auto_yes:
        use_recommended = Confirm.ask("使用此选题？", default=True)
        if not use_recommended:
            topic_id_input = Prompt.ask("请输入选题 ID")
            return topic_id_input.zfill(3)

    return best["id"]


def step_script(channel: str, config: dict, topic_id: str, auto_yes: bool) -> bool:
    """Step 2: 生成视频脚本"""
    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from generate_script import load_topic, generate_script, save_script, update_topic_status

        topic = load_topic(channel, topic_id)
        # 检查脚本是否已存在
        script_file = list((ROOT / "channels" / channel / "scripts").glob(f"{topic_id}_*.md"))
        if script_file:
            console.print(f"[dim]脚本已存在: {script_file[0].name}[/dim]")
            if not auto_yes and not Confirm.ask("重新生成脚本？", default=False):
                return True

        script = generate_script(channel, topic, config)
        script_path = save_script(channel, topic, script)
        update_topic_status(channel, topic_id, "scripting")
        console.print(f"[green]脚本已保存: {script_path}[/green]")

        if not auto_yes:
            console.print("[dim]你可以在继续之前查看和修改脚本[/dim]")
            Confirm.ask("脚本检查完毕，继续？", default=True)

        return True
    except Exception as e:
        console.print(f"[red]脚本生成失败: {e}[/red]")
        console.print(traceback.format_exc())
        return False


def step_audio(channel: str, config: dict, topic_id: str) -> bool:
    """Step 3: TTS 配音合成"""
    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from synthesize_audio import synthesize_audio
        synthesize_audio(channel, topic_id, config)
        return True
    except Exception as e:
        console.print(f"[red]配音合成失败: {e}[/red]")
        console.print(traceback.format_exc())
        return False


def step_video(channel: str, config: dict, topic_id: str) -> bool:
    """Step 4: 视频合成"""
    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from compose_video import run_compose
        run_compose(channel, topic_id, config)
        return True
    except Exception as e:
        console.print(f"[red]视频合成失败: {e}[/red]")
        console.print(traceback.format_exc())
        return False


def step_upload(channel: str, config: dict, topic_id: str, schedule: bool, auto_yes: bool) -> bool:
    """Step 5: 上传到 YouTube"""
    try:
        # 显示上传前确认信息
        video_path = ROOT / "channels" / channel / "videos" / f"{topic_id}.mp4"
        if video_path.exists():
            size_mb = video_path.stat().st_size / 1024 / 1024
            console.print(f"[dim]视频文件: {video_path.name} ({size_mb:.1f} MB)[/dim]")

        if not auto_yes:
            confirm = Confirm.ask("⚠️  即将上传到 YouTube，确认？", default=True)
            if not confirm:
                console.print("[yellow]已跳过上传步骤[/yellow]")
                return False

        sys.path.insert(0, str(ROOT / "pipeline"))
        from upload import run_upload
        run_upload(channel, topic_id, config, schedule=schedule)
        return True
    except Exception as e:
        console.print(f"[red]上传失败: {e}[/red]")
        console.print(traceback.format_exc())
        return False


def step_analytics(channel: str, config: dict) -> bool:
    """Step 6: 数据追踪"""
    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from analytics import run_daily_report
        run_daily_report(channel, config)
        return True
    except Exception as e:
        console.print(f"[red]数据追踪失败: {e}[/red]")
        console.print(traceback.format_exc())
        return False


# ──────────────────────────── 主流程 ────────────────────────────

def run_daily(
    channel: str,
    start_step: int = 1,
    topic_id_override: str | None = None,
    auto_yes: bool = False,
    schedule: bool = True,
) -> None:
    config = load_config(channel)
    print_header(channel, config)

    # 显示当前选题库状态
    show_progress_summary(channel)
    console.print()

    # 显示步骤计划
    console.print("[bold]执行计划:[/bold]")
    for step in STEPS:
        if step["id"] >= start_step:
            console.print(f"  {step['emoji']} Step {step['id']}: {step['name']}")
    console.print()

    topic_id = topic_id_override

    for step in STEPS:
        if step["id"] < start_step:
            console.print(f"[dim]⏭  跳过 Step {step['id']}: {step['name']}[/dim]")
            continue

        print_step_banner(step)

        # ── Step 1: 选题 ──
        if step["id"] == 1:
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            topic_id = step_topics(channel, config, topic_id_override, auto_yes)
            if topic_id:
                console.print(f"[green]✓ 本次处理选题 ID: {topic_id}[/green]")
            else:
                console.print("[red]无法确定选题，流程终止[/red]")
                return

        # ── Step 2: 脚本 ──
        elif step["id"] == 2:
            if not topic_id:
                console.print("[red]没有选题 ID，请从 Step 1 开始[/red]")
                return
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            ok = step_script(channel, config, topic_id, auto_yes)
            print_step_result(ok)
            if not ok:
                if not auto_yes and Confirm.ask("步骤失败，是否继续后续步骤？", default=False):
                    continue
                return

        # ── Step 3: 配音 ──
        elif step["id"] == 3:
            if not topic_id:
                console.print("[red]没有选题 ID，请从 Step 1 开始[/red]")
                return
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            ok = step_audio(channel, config, topic_id)
            print_step_result(ok)
            if not ok:
                if not auto_yes and Confirm.ask("步骤失败，是否继续？", default=False):
                    continue
                return

        # ── Step 4: 视频合成 ──
        elif step["id"] == 4:
            if not topic_id:
                console.print("[red]没有选题 ID，请从 Step 1 开始[/red]")
                return
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            ok = step_video(channel, config, topic_id)
            print_step_result(ok)
            if not ok:
                if not auto_yes and Confirm.ask("步骤失败，是否继续？", default=False):
                    continue
                return

        # ── Step 5: 上传 ──
        elif step["id"] == 5:
            if not topic_id:
                console.print("[red]没有选题 ID，请从 Step 1 开始[/red]")
                return
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            ok = step_upload(channel, config, topic_id, schedule, auto_yes)
            print_step_result(ok)
            if not ok:
                if not auto_yes and Confirm.ask("上传失败，是否继续追踪数据？", default=True):
                    continue
                return

        # ── Step 6: 数据追踪 ──
        elif step["id"] == 6:
            if not confirm_step(step, auto_yes):
                console.print("[yellow]已跳过[/yellow]")
                continue
            ok = step_analytics(channel, config)
            print_step_result(ok)

        console.print()

    # 完成
    console.print(Panel(
        "[bold green]🎉 今日生产流程全部完成！[/bold green]\n\n"
        "记得：\n"
        "• 检查已上传视频的评论\n"
        "• 在 Community 发帖互动\n"
        "• 更新下一期选题排期",
        title="✅ 完成",
        border_style="green",
    ))


def main():
    parser = argparse.ArgumentParser(description="YouTube 视频生产全流水线（分步确认）")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--step", "-s", type=int, default=1, choices=range(1, 7),
                        help="从哪个步骤开始（1-6，用于断点续跑）")
    parser.add_argument("--topic-id", "-t", help="指定选题 ID（跳过选题推荐）")
    parser.add_argument("--yes", "-y", action="store_true", help="全部自动确认（CI/无人值守模式）")
    parser.add_argument("--no-schedule", action="store_true", help="立即发布，不排期")
    args = parser.parse_args()

    run_daily(
        channel=args.channel,
        start_step=args.step,
        topic_id_override=args.topic_id.zfill(3) if args.topic_id else None,
        auto_yes=args.yes,
        schedule=not args.no_schedule,
    )


if __name__ == "__main__":
    main()
