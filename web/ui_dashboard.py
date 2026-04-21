"""
总览页组件 — 展示频道概况、选题库状态、待办事项

功能：
  - 频道选择下拉框（支持从 YouTube API 同步）
  - 选题库状态统计表（各状态数量）
  - 频道配置概要
  - 最近选题列表（Top 5 by 潜力）
  - 待办事项提示（pending 不足、待上传等）
"""

from pathlib import Path
from typing import Any

import gradio as gr
import yaml

ROOT = Path(__file__).parent.parent

# ──────────────────────────── 频道同步 ────────────────────────────

def _list_channels() -> list[str]:
    """扫描 channels/ 目录，返回所有频道目录名。"""
    channels_dir = ROOT / "channels"
    if not channels_dir.exists():
        return []
    return [
        d.name
        for d in channels_dir.iterdir()
        if d.is_dir() and (d / "config.yaml").exists()
    ]


def sync_channels_from_youtube() -> tuple[str, list[str]]:
    """
    从 YouTube API 同步频道列表。
    返回: (状态消息, 更新后的频道列表)
    """
    try:
        from pipeline.sync_channels import sync_youtube_channels
        configured, unconfigured = sync_youtube_channels()
        channels = _list_channels()
        return f"✅ 同步完成！已配置 {len(configured)} 个，新建 {len(unconfigured)} 个配置", channels
    except FileNotFoundError:
        return "⚠️ 未找到 YouTube API 凭据，请先运行 `python pipeline/sync_channels.py --auth <频道名>` 进行授权", _list_channels()
    except Exception as e:
        return f"❌ 同步失败: {str(e)[:100]}", _list_channels()


def _load_config(channel: str) -> dict:
    """加载频道配置"""
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_topics(channel: str) -> list[dict]:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return []
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("topics") or []


# ──────────────────────────── 状态展示 ────────────────────────────

STATUS_INFO = {
    "pending":    ("⏳ pending",    "待制作"),
    "scripting":  ("📝 scripting",  "脚本生成中"),
    "producing":  ("🎬 producing",  "视频制作中"),
    "scheduled":  ("📅 scheduled",  "待上传"),
    "published":  ("✅ published",  "已发布"),
    "archived":   ("📦 archived",   "已归档"),
}


def _build_status_table(channel: str) -> str:
    """构建选题库状态统计的 Markdown 表格。"""
    topics = _load_topics(channel)
    if not topics:
        return "⚠️ 选题库为空，请先生成选题"

    status_counts: dict[str, int] = {}
    for t in topics:
        s = t.get("status", "unknown")
        status_counts[s] = status_counts.get(s, 0) + 1

    lines = [
        "| 状态 | 数量 | 说明 |",
        "|:-----|:----:|:-----|",
    ]
    for status in ["pending", "scripting", "producing", "scheduled", "published", "archived"]:
        count = status_counts.get(status, 0)
        if count > 0 or status in ("pending", "published"):
            label, desc = STATUS_INFO.get(status, (status, ""))
            lines.append(f"| {label} | **{count}** | {desc} |")

    for status, count in status_counts.items():
        if status not in STATUS_INFO:
            lines.append(f"| ❓ {status} | **{count}** | 未知状态 |")

    total = len(topics)
    lines.append(f"| **合计** | **{total}** | ")

    return "\n".join(lines)


def _build_config_summary(channel: str) -> str:
    """构建频道配置概要的 Markdown 文本。"""
    config = _load_config(channel)
    ch = config.get("channel", {})
    content = config.get("content", {})
    ai = config.get("ai", {})
    tts = config.get("tts", {})
    video = config.get("video", {})

    lines = [
        f"### 📺 频道信息",
        f"- **名称**: {ch.get('name', '—')}",
        f"- **Handle**: @{ch.get('handle', '—')}",
        f"- **语言**: {ch.get('language', '—')}",
        f"- **赛道**: {ch.get('niche', '—')}",
        f"",
        f"### 📅 发布策略",
        f"- **频率**: {content.get('upload_frequency', '—')}",
        f"- **时间**: {content.get('upload_time', '—')} ({content.get('timezone', '—')})",
        f"- **视频格式**: {content.get('video_format', '—')}",
        f"- **目标时长**: {content.get('target_duration_min', '—')} 分钟",
        f"",
        f"### 🤖 AI 配置",
        f"- **模型**: {ai.get('model', '—')}",
        f"- **每批选题**: {ai.get('topics_per_batch', '—')}",
        f"",
        f"### 🎙️ TTS 配置",
        f"- **引擎**: {tts.get('provider', '—')}",
        f"- **语速**: {tts.get('speed', '—')}",
        f"",
        f"### 🎬 视频配置",
        f"- **分辨率**: {video.get('resolution', '—')}",
        f"- **帧率**: {video.get('fps', '—')} fps",
        f"- **字幕**: {'✅ 开启' if video.get('subtitles', {}).get('enabled') else '❌ 关闭'}",
    ]
    return "\n".join(lines)


def _build_top_topics(channel: str, limit: int = 5) -> str:
    """展示潜力最高的 N 个 pending 选题。"""
    topics = _load_topics(channel)
    pending = [t for t in topics if t.get("status") == "pending"]
    if not pending:
        return "暂无 pending 选题，请先生成选题"

    pending.sort(key=lambda t: t.get("estimated_virality", 0), reverse=True)
    top = pending[:limit]

    lines = [
        "| # | ID | 选题 | 分类 | 潜力 |",
        "|--:|:--:|:-----|:-----|:----:|",
    ]
    for i, t in enumerate(top, 1):
        v = t.get("estimated_virality", 0)
        stars = "🔥" if v >= 8 else "⭐" if v >= 6 else "📌"
        lines.append(
            f"| {i} | {t.get('id', '')} | "
            f"{t.get('topic', '')} | "
            f"{t.get('category', '')} | "
            f"{stars} {v} |"
        )
    return "\n".join(lines)


def _build_todos(channel: str) -> str:
    """构建待办事项提示。"""
    topics = _load_topics(channel)
    config = _load_config(channel)
    todos = []

    pending_count = sum(1 for t in topics if t.get("status") == "pending")
    scheduled_count = sum(1 for t in topics if t.get("status") == "scheduled")

    threshold = config.get("ai", {}).get("topics_per_batch", 30) // 3
    if pending_count < threshold:
        todos.append(
            f"🔴 **选题不足** — pending 仅 {pending_count} 个，建议补充到 {threshold}+ "
            f"（去「选题管理」页生成）"
        )

    if scheduled_count > 0:
        todos.append(
            f"🟡 **待上传视频** — {scheduled_count} 个选题已排期待上传"
        )

    producing = [t for t in topics if t.get("status") == "producing"]
    if producing:
        ids = ", ".join(t.get("id", "") for t in producing)
        todos.append(
            f"🟡 **制作中选题** — {len(producing)} 个选题正在制作中 (ID: {ids})，请检查是否需要继续"
        )

    scripting = [t for t in topics if t.get("status") == "scripting"]
    if scripting:
        ids = ", ".join(t.get("id", "") for t in scripting)
        todos.append(
            f"📝 **脚本生成中** — {len(scripting)} 个选题正在生成脚本 (ID: {ids})"
        )

    if not todos:
        todos.append("✅ **一切就绪** — 当前没有需要关注的事项")

    return "\n".join(f"- {t}" for t in todos)


# ──────────────────────────── 刷新总览 ────────────────────────────

def refresh_dashboard(channel: str) -> tuple[str, str, str, str]:
    """刷新总览页所有面板，返回 (状态表, 配置概要, 热门选题, 待办事项)。"""
    if not channel:
        gr.Warning("请先选择频道")
        return "请选择频道", "", "", ""

    try:
        status_md = _build_status_table(channel)
        config_md = _build_config_summary(channel)
        topics_md = _build_top_topics(channel)
        todos_md = _build_todos(channel)
    except FileNotFoundError as e:
        gr.Warning(f"频道配置文件不存在：{e}")
        return f"⚠️ 配置文件缺失：{e}", "", "", ""
    except Exception as e:
        gr.Warning(f"加载总览数据失败：{e}")
        return f"❌ 加载失败：{e}", "", "", ""

    return status_md, config_md, topics_md, todos_md


# ──────────────────────────── 构建 Gradio 组件 ────────────────────────────

def build_dashboard_tab() -> dict:
    """构建总览 Tab 页，返回包含 inputs/outputs 引用的字典供 app.load() 使用。"""

    channels = _list_channels()
    default_channel = channels[0] if channels else ""

    with gr.Column():
        # 顶部：频道选择 + 刷新按钮 + 同步按钮
        with gr.Row():
            channel_dropdown = gr.Dropdown(
                choices=channels,
                value=default_channel,
                label="📁 选择频道",
                scale=2,
                info="从 YouTube 账号同步的频道列表",
            )
            refresh_btn = gr.Button("🔄 刷新总览", variant="primary", scale=1)
            sync_btn = gr.Button("🔗 同步 YouTube 频道", variant="secondary", scale=1)

        # 同步状态提示
        sync_status = gr.Markdown("", visible=len(channels) == 0)

        # 频道列表信息
        if channels:
            channel_info = f"已配置 **{len(channels)}** 个频道"
        else:
            channel_info = "⚠️ 暂无频道，请点击「同步 YouTube 频道」从账号获取"
        channel_count = gr.Markdown(channel_info)

        # 四个面板
        with gr.Row():
            with gr.Column(scale=1):
                status_md = gr.Markdown(
                    value="选择频道后点击「刷新总览」",
                    label="📊 选题库状态",
                )
            with gr.Column(scale=1):
                todos_md = gr.Markdown(
                    value="",
                    label="📋 待办事项",
                )

        with gr.Row():
            config_md = gr.Markdown(
                value="",
                label="⚙️ 频道配置",
            )

        with gr.Row():
            topics_md = gr.Markdown(
                value="",
                label="🔥 最热 Pending 选题 (Top 5)",
            )

        # 事件绑定
        refresh_btn.click(
            fn=refresh_dashboard,
            inputs=[channel_dropdown],
            outputs=[status_md, config_md, topics_md, todos_md],
        )

        # 切换频道时自动刷新
        channel_dropdown.change(
            fn=refresh_dashboard,
            inputs=[channel_dropdown],
            outputs=[status_md, config_md, topics_md, todos_md],
        )

        # 同步 YouTube 频道
        def on_sync_channels():
            try:
                from pipeline.sync_channels import sync_youtube_channels, _list_channels
                configured, unconfigured = sync_youtube_channels()
                channels = _list_channels()
                msg = f"✅ 同步完成！已配置 {len(configured)} 个，新建 {len(unconfigured)} 个配置"
                return msg, gr.update(choices=channels, value=channels[0] if channels else None), gr.update(visible=True)
            except FileNotFoundError as e:
                return f"⚠️ 凭据文件不存在: {e}", gr.update(), gr.update(visible=True)
            except Exception as e:
                return f"❌ 同步失败: {str(e)[:100]}", gr.update(), gr.update(visible=True)

        sync_btn.click(
            fn=on_sync_channels,
            outputs=[sync_status, channel_dropdown, sync_status],
        )

    # 返回组件引用，供 app.load() 使用
    return {
        "inputs": [channel_dropdown],
        "outputs": [status_md, config_md, topics_md, todos_md],
    }
