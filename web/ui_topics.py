"""
选题管理页组件 — 生成选题、查看/筛选选题库

功能：
  - 一键生成选题（填数量 → 点按钮）
  - 选题列表展示（支持按状态筛选）
  - 选题详情查看
  - 选题状态手动切换
  - 实时日志输出
"""

import sys
import traceback
from pathlib import Path
from typing import Any

import gradio as gr
import yaml

ROOT = Path(__file__).parent.parent

# ──────────────────────────── 数据读取 ────────────────────────────

def _load_config(channel: str) -> dict:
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


def _save_topics(channel: str, topics: list[dict]) -> None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    topics_path.parent.mkdir(parents=True, exist_ok=True)
    with open(topics_path, "w", encoding="utf-8") as f:
        yaml.dump({"topics": topics}, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


def _list_channels() -> list[str]:
    channels_dir = ROOT / "channels"
    if not channels_dir.exists():
        return []
    return [
        d.name
        for d in channels_dir.iterdir()
        if d.is_dir() and (d / "config.yaml").exists()
    ]


# ──────────────────────────── 选题列表展示 ────────────────────────────

STATUS_EMOJI = {
    "pending": "⏳",
    "scripting": "📝",
    "producing": "🎬",
    "scheduled": "📅",
    "published": "✅",
    "archived": "📦",
}


def _topics_to_table(topics: list[dict]) -> list[list[str]]:
    """将选题列表转为 Gradio Dataframe 的行数据。"""
    rows = []
    for t in topics:
        v = t.get("estimated_virality", 0)
        status = t.get("status", "unknown")
        emoji = STATUS_EMOJI.get(status, "❓")
        rows.append([
            t.get("id", ""),
            t.get("topic", ""),
            t.get("category", ""),
            f"{emoji} {status}",
            str(v),
            t.get("created_at", ""),
        ])
    return rows


COLUMNS = ["ID", "选题", "分类", "状态", "潜力", "创建日期"]


# ──────────────────────────── 业务逻辑 ────────────────────────────

def load_topics_table(channel: str, status_filter: str) -> tuple:
    """加载选题列表到 Dataframe。返回 (dataframe_rows, count_text)。"""
    if not channel:
        gr.Warning("请先选择频道")
        return [], "请选择频道"

    try:
        topics = _load_topics(channel)
    except FileNotFoundError as e:
        gr.Warning(f"选题库文件不存在：{e}")
        return [], "⚠️ 选题库文件缺失"
    except Exception as e:
        gr.Warning(f"加载选题库失败：{e}")
        return [], f"❌ 加载失败：{e}"

    if status_filter and status_filter != "全部":
        topics = [t for t in topics if t.get("status") == status_filter]

    rows = _topics_to_table(topics)
    count_text = f"共 {len(rows)} 个选题"
    return rows, count_text


def generate_new_topics(channel: str, count: int) -> tuple:
    """调用 pipeline 生成新选题。返回 (日志输出, dataframe_rows, count_text)。"""
    if not channel:
        gr.Warning("请先选择频道")
        return "❌ 请先选择频道", [], ""

    log_lines = []
    log_lines.append(f"🔹 开始为频道 [{channel}] 生成 {count} 个选题...\n")

    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from generate_topics import generate_topics as _gen_topics
        from generate_topics import save_topics as _save_topics

        new_topics = _gen_topics(channel, count)
        log_lines.append(f"✅ AI 已生成 {len(new_topics)} 个选题\n")

        for i, t in enumerate(new_topics, 1):
            v = t.get("estimated_virality", 0)
            log_lines.append(
                f"  {i}. [{v}/10] {t.get('topic', '')} "
                f"— {t.get('category', '')}"
            )
        log_lines.append("")

        _save_topics(channel, new_topics)
        log_lines.append(f"✅ 已保存到选题库\n")

    except KeyError as e:
        msg = f"API Key 未配置：{e}，请检查 .env 文件"
        gr.Error(msg)
        log_lines.append(f"❌ {msg}\n")
    except ConnectionError as e:
        msg = f"网络连接失败：{e}"
        gr.Error(msg)
        log_lines.append(f"❌ {msg}\n")
    except Exception as e:
        err_type = type(e).__name__
        log_lines.append(f"❌ 生成失败: {e}\n")
        log_lines.append(traceback.format_exc())
        gr.Error(f"选题生成失败（{err_type}）：{e}")

    log_text = "\n".join(log_lines)

    rows, count_text = load_topics_table(channel, "全部")
    return log_text, rows, count_text


def get_topic_detail(channel: str, topic_id: str) -> str:
    """获取选题详情，返回 Markdown 格式。"""
    if not channel or not topic_id:
        gr.Warning("请选择频道并输入选题 ID")
        return "请选择频道并输入选题 ID"

    try:
        topics = _load_topics(channel)
    except Exception as e:
        gr.Warning(f"加载选题库失败：{e}")
        return f"❌ 加载失败：{e}"

    topic_id = topic_id.strip().zfill(3)
    topic = next((t for t in topics if t.get("id") == topic_id), None)

    if not topic:
        gr.Warning(f"未找到 ID 为 {topic_id} 的选题")
        return f"❌ 未找到 ID 为 {topic_id} 的选题"

    lines = [
        f"### 📋 选题详情 — {topic.get('id', '')}",
        f"",
        f"| 字段 | 内容 |",
        f"|:-----|:-----|",
        f"| **选题** | {topic.get('topic', '')} |",
        f"| **状态** | {STATUS_EMOJI.get(topic.get('status', ''), '❓')} {topic.get('status', '')} |",
        f"| **分类** | {topic.get('category', '')} |",
        f"| **潜力** | {topic.get('estimated_virality', 0)}/10 |",
        f"| **创建日期** | {topic.get('created_at', '')} |",
        f"| **发布日期** | {topic.get('published_at', '—') or '—'} |",
        f"| **视频 ID** | {topic.get('video_id', '—') or '—'} |",
        f"| **播放量** | {topic.get('views', 0)} |",
        f"",
        f"**🎯 钩子开头**",
        f"> {topic.get('hook', '—')}",
        f"",
        f"**🔑 关键词**: {', '.join(topic.get('keywords', [])) or '—'}",
        f"",
        f"**📝 要点**:",
    ]
    for kp in topic.get("key_points", []):
        lines.append(f"  - {kp}")

    return "\n".join(lines)


def update_topic_status(channel: str, topic_id: str, new_status: str) -> tuple:
    """手动更新选题状态。返回 (操作结果, dataframe_rows, count_text)。"""
    if not channel or not topic_id:
        gr.Warning("请选择频道并输入选题 ID")
        return "❌ 请选择频道并输入选题 ID", [], ""

    try:
        topic_id = topic_id.strip().zfill(3)
        topics = _load_topics(channel)
        found = False

        for t in topics:
            if t.get("id") == topic_id:
                old_status = t.get("status", "")
                t["status"] = new_status
                found = True
                break

        if not found:
            gr.Warning(f"未找到 ID 为 {topic_id} 的选题")
            return f"❌ 未找到 ID 为 {topic_id} 的选题", [], ""

        _save_topics(channel, topics)
        result = f"✅ 选题 {topic_id} 状态已从 [{old_status}] 变更为 [{new_status}]"
    except Exception as e:
        gr.Error(f"状态更新失败：{e}")
        result = f"❌ 更新失败：{e}"

    rows, count_text = load_topics_table(channel, "全部")
    return result, rows, count_text


# ──────────────────────────── 构建 Gradio 组件 ────────────────────────────

def build_topics_tab() -> dict:
    """构建选题管理 Tab 页，返回包含 inputs/outputs 的字典。"""

    channels = _list_channels()
    default_channel = channels[0] if channels else ""
    status_choices = ["全部", "pending", "scripting", "producing", "scheduled", "published", "archived"]

    with gr.Column():
        # ── 顶部：频道选择 ──
        with gr.Row():
            channel_dropdown = gr.Dropdown(
                choices=channels,
                value=default_channel,
                label="📁 选择频道",
                scale=3,
            )
            status_filter = gr.Dropdown(
                choices=status_choices,
                value="全部",
                label="🔍 状态筛选",
                scale=2,
            )
            load_btn = gr.Button("📋 加载选题", variant="secondary", scale=1)

        # ── 生成选题区 ──
        gr.Markdown("### 🤖 生成新选题")
        with gr.Row():
            topic_count = gr.Number(
                value=30,
                label="生成数量",
                minimum=1,
                maximum=100,
                step=1,
                scale=1,
            )
            gen_btn = gr.Button("🚀 一键生成选题", variant="primary", scale=2)

        gen_log = gr.Textbox(
            label="📜 生成日志",
            lines=8,
            max_lines=20,
            interactive=False,
        )

        # ── 选题列表 ──
        gr.Markdown("### 📋 选题库")
        count_text = gr.Markdown(value="")
        topics_df = gr.Dataframe(
            headers=COLUMNS,
            label="选题列表（点击行查看详情）",
            interactive=False,
            wrap=True,
            column_widths=["50px", "300px", "80px", "100px", "50px", "90px"],
        )

        # ── 选题详情 & 状态变更 ──
        with gr.Row():
            with gr.Column(scale=2):
                detail_id = gr.Textbox(
                    label="输入选题 ID 查看详情",
                    placeholder="如: 001",
                    scale=1,
                )
                detail_btn = gr.Button("📄 查看详情", variant="secondary")
                detail_md = gr.Markdown(value="输入选题 ID 后点击「查看详情」")

            with gr.Column(scale=1):
                gr.Markdown("### 🔄 状态变更")
                change_id = gr.Textbox(
                    label="选题 ID",
                    placeholder="如: 001",
                )
                new_status = gr.Dropdown(
                    choices=["pending", "scripting", "producing", "scheduled", "published", "archived"],
                    label="新状态",
                )
                change_btn = gr.Button("✅ 更新状态", variant="primary")
                change_result = gr.Markdown(value="")

        # ── 事件绑定 ──

        load_btn.click(
            fn=load_topics_table,
            inputs=[channel_dropdown, status_filter],
            outputs=[topics_df, count_text],
        )

        status_filter.change(
            fn=load_topics_table,
            inputs=[channel_dropdown, status_filter],
            outputs=[topics_df, count_text],
        )

        channel_dropdown.change(
            fn=load_topics_table,
            inputs=[channel_dropdown, status_filter],
            outputs=[topics_df, count_text],
        )

        gen_btn.click(
            fn=generate_new_topics,
            inputs=[channel_dropdown, topic_count],
            outputs=[gen_log, topics_df, count_text],
        )

        detail_btn.click(
            fn=get_topic_detail,
            inputs=[channel_dropdown, detail_id],
            outputs=[detail_md],
        )

        change_btn.click(
            fn=update_topic_status,
            inputs=[channel_dropdown, change_id, new_status],
            outputs=[change_result, topics_df, count_text],
        )

        def on_dataframe_select(evt: gr.SelectData):
            if evt.value and evt.row is not None:
                return str(evt.value) if evt.col == 0 else ""
            return ""

        topics_df.select(
            fn=on_dataframe_select,
            outputs=[detail_id],
        )

    # 返回组件引用，供 app.load() 使用
    return {
        "inputs": [channel_dropdown, status_filter],
        "outputs": [topics_df, count_text],
    }
