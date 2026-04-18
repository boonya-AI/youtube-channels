"""
流水线操作页组件 — 6 步流水线一键执行，实时日志输出

功能：
  - 选择频道 + 选择步骤
  - 单步执行：每步点按钮独立运行
  - 全流程执行：一键跑完全部 6 步
  - 指定选题 ID
  - 实时日志输出（使用 LogCapture 捕获 pipeline 输出）
  - 执行进度条
"""

import sys
import traceback
from pathlib import Path
from typing import Any, Generator

import gradio as gr
import yaml

ROOT = Path(__file__).parent.parent

# 导入日志捕获
sys.path.insert(0, str(ROOT / "web"))
from log_capture import get_global_capture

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


def _list_channels() -> list[str]:
    channels_dir = ROOT / "channels"
    if not channels_dir.exists():
        return []
    return [
        d.name
        for d in channels_dir.iterdir()
        if d.is_dir() and (d / "config.yaml").exists()
    ]


def _get_pending_topics(channel: str) -> list[dict]:
    """获取 pending 选题列表。"""
    topics = _load_topics(channel)
    return [t for t in topics if t.get("status") == "pending"]


def _get_pending_choices(channel: str) -> list[str]:
    """获取 pending 选题的选项列表（用于下拉框）。"""
    pending = _get_pending_topics(channel)
    if not pending:
        return ["(无 pending 选题)"]
    pending.sort(key=lambda t: t.get("estimated_virality", 0), reverse=True)
    return [
        f"{t['id']} — {t.get('topic', '')} (潜力:{t.get('estimated_virality', '?')})"
        for t in pending
    ]


def _parse_topic_id_from_choice(choice: str) -> str:
    """从下拉框选项中解析出选题 ID。"""
    if not choice or choice.startswith("("):
        return ""
    return choice.split(" — ")[0].strip()


# ──────────────────────────── 步骤定义 ────────────────────────────

STEPS = [
    {"id": 1, "name": "💡 检查/生成选题",  "key": "topics"},
    {"id": 2, "name": "📝 生成视频脚本",   "key": "script"},
    {"id": 3, "name": "🎙️ TTS 配音合成",  "key": "audio"},
    {"id": 4, "name": "🎬 视频合成",       "key": "video"},
    {"id": 5, "name": "⬆️ 上传到 YouTube", "key": "upload"},
    {"id": 6, "name": "📊 数据追踪",       "key": "analytics"},
]


# ──────────────────────────── 执行函数 ────────────────────────────

def _ensure_pipeline_imports():
    """确保 pipeline 模块可被 import。"""
    pipeline_dir = str(ROOT / "pipeline")
    if pipeline_dir not in sys.path:
        sys.path.insert(0, pipeline_dir)


def _run_step(channel: str, step_key: str, topic_id: str, schedule: bool) -> str:
    """执行单个步骤，返回日志文本。"""
    capture = get_global_capture()
    capture.clear()
    console = capture.get_console()
    _ensure_pipeline_imports()

    config = _load_config(channel)

    try:
        if step_key == "topics":
            from generate_topics import generate_topics, save_topics, display_topics

            pending = _get_pending_topics(channel)
            if len(pending) >= 5:
                console.print(f"[green]✓ 已有 {len(pending)} 个 pending 选题，无需补充[/green]")
                best = max(pending, key=lambda t: t.get("estimated_virality", 0))
                return capture.get_output() + f"\n\n📌 推荐选题 ID: {best['id']}"

            console.print(f"[yellow]⚠️  pending 选题不足（{len(pending)} 个），开始生成...[/yellow]")
            count = config.get("ai", {}).get("topics_per_batch", 30)
            new_topics = generate_topics(channel, count)
            display_topics(new_topics)
            save_topics(channel, new_topics)
            console.print(f"[green]✓ 已生成并保存 {len(new_topics)} 个选题[/green]")

        elif step_key == "script":
            from generate_script import load_topic, generate_script, save_script, update_topic_status

            if not topic_id:
                gr.Warning("请先指定选题 ID")
                return "❌ 请先指定选题 ID"
            topic = load_topic(channel, topic_id)
            script = generate_script(channel, topic, config)
            script_path = save_script(channel, topic, script)
            update_topic_status(channel, topic_id, "scripting")
            console.print(f"[green]✓ 脚本已保存: {script_path}[/green]")

        elif step_key == "audio":
            from synthesize_audio import synthesize_audio

            if not topic_id:
                gr.Warning("请先指定选题 ID")
                return "❌ 请先指定选题 ID"
            synthesize_audio(channel, topic_id, config)
            console.print("[green]✓ 配音合成完成[/green]")

        elif step_key == "video":
            from compose_video import run_compose

            if not topic_id:
                gr.Warning("请先指定选题 ID")
                return "❌ 请先指定选题 ID"
            run_compose(channel, topic_id, config)
            console.print("[green]✓ 视频合成完成[/green]")

        elif step_key == "upload":
            from upload import run_upload

            if not topic_id:
                gr.Warning("请先指定选题 ID")
                return "❌ 请先指定选题 ID"
            run_upload(channel, topic_id, config, schedule=schedule)
            console.print("[green]✓ 上传完成[/green]")

        elif step_key == "analytics":
            from analytics import run_daily_report

            run_daily_report(channel, config)
            console.print("[green]✓ 数据追踪完成[/green]")

        else:
            gr.Error(f"未知步骤: {step_key}")
            return f"❌ 未知步骤: {step_key}"

        return capture.get_output()

    except KeyError as e:
        error_log = capture.get_output()
        msg = f"API Key 未配置：{e}，请检查 .env 文件"
        gr.Error(msg)
        error_log += f"\n\n❌ {msg}\n{traceback.format_exc()}"
        return error_log
    except (ConnectionError, TimeoutError) as e:
        error_log = capture.get_output()
        msg = f"网络连接失败：{e}"
        gr.Error(msg)
        error_log += f"\n\n❌ {msg}\n{traceback.format_exc()}"
        return error_log
    except PermissionError as e:
        error_log = capture.get_output()
        msg = f"权限不足或认证失败：{e}"
        gr.Error(msg)
        error_log += f"\n\n❌ {msg}\n{traceback.format_exc()}"
        return error_log
    except FileNotFoundError as e:
        error_log = capture.get_output()
        msg = f"文件不存在：{e}"
        gr.Error(msg)
        error_log += f"\n\n❌ {msg}\n{traceback.format_exc()}"
        return error_log
    except Exception as e:
        error_log = capture.get_output()
        err_type = type(e).__name__
        # 识别 YouTube API 错误
        if "youtube" in str(e).lower() or "upload" in str(e).lower():
            msg = f"YouTube 访问失败：{e}"
        elif "quota" in str(e).lower():
            msg = f"YouTube API 配额已用尽：{e}"
        elif "oauth" in str(e).lower() or "auth" in str(e).lower():
            msg = f"YouTube 认证失败，请检查 OAuth 凭据：{e}"
        else:
            msg = f"执行失败（{err_type}）：{e}"
        gr.Error(msg)
        error_log += f"\n\n❌ {msg}\n{traceback.format_exc()}"
        return error_log


def run_single_step(channel: str, step_choice: str, topic_choice: str, schedule: bool) -> str:
    """执行单个步骤（按钮回调）。"""
    if not channel:
        gr.Warning("请先选择频道")
        return "❌ 请先选择频道"

    step_key = step_choice.split(":")[0].strip() if step_choice else ""
    if not step_key:
        gr.Warning("请选择要执行的步骤")
        return "❌ 请选择要执行的步骤"

    topic_id = _parse_topic_id_from_choice(topic_choice) if topic_choice else ""

    return _run_step(channel, step_key, topic_id, schedule)


def run_full_pipeline(channel: str, topic_choice: str, schedule: bool) -> Generator[str, None, None]:
    """全流程执行（生成器，逐步输出进度）。"""
    if not channel:
        gr.Warning("请先选择频道")
        yield "❌ 请先选择频道"
        return

    topic_id = _parse_topic_id_from_choice(topic_choice) if topic_choice else ""

    full_log = f"🚀 开始全流程执行 — 频道: {channel}\n"
    if topic_id:
        full_log += f"📌 选题 ID: {topic_id}\n"
    full_log += "=" * 60 + "\n\n"
    yield full_log

    for step in STEPS:
        step_key = step["key"]
        step_name = step["name"]

        full_log += f"\n{'─' * 40}\n"
        full_log += f"▶ Step {step['id']}: {step_name}\n"
        full_log += f"{'─' * 40}\n"
        yield full_log

        result = _run_step(channel, step_key, topic_id, schedule)

        if "❌" in result:
            full_log += result + "\n\n⛔ 流程中断\n"
            yield full_log
            return

        full_log += result + "\n"

        if step_key == "topics" and not topic_id:
            pending = _get_pending_topics(channel)
            if pending:
                best = max(pending, key=lambda t: t.get("estimated_virality", 0))
                topic_id = best["id"]
                full_log += f"\n📌 自动选择选题 ID: {topic_id} — {best.get('topic', '')}\n"

        yield full_log

    full_log += f"\n{'=' * 60}\n"
    full_log += "🎉 全流程执行完成！\n"
    yield full_log


def refresh_topic_choices(channel: str) -> gr.update:
    """刷新选题下拉框选项。"""
    if not channel:
        return gr.update(choices=["(无 pending 选题)"], value="")
    choices = _get_pending_choices(channel)
    default = choices[0] if choices else ""
    return gr.update(choices=choices, value=default)


# ──────────────────────────── 构建 Gradio 组件 ────────────────────────────

def build_pipeline_tab() -> dict:
    """构建流水线操作 Tab 页，返回包含 inputs/outputs 的字典。"""

    channels = _list_channels()
    default_channel = channels[0] if channels else ""
    step_choices = [f"{s['key']}: {s['name']}" for s in STEPS]

    with gr.Column():
        # ── 顶部：频道 + 选题选择 ──
        with gr.Row():
            channel_dropdown = gr.Dropdown(
                choices=channels,
                value=default_channel,
                label="📁 选择频道",
                scale=2,
            )
            topic_dropdown = gr.Dropdown(
                choices=[],
                label="📌 选择选题（Step 2-5 需要）",
                scale=3,
            )
            schedule_check = gr.Checkbox(
                value=True,
                label="排期上传",
                scale=1,
            )

        # ── 单步执行区 ──
        gr.Markdown("### 🔧 单步执行")
        with gr.Row():
            step_dropdown = gr.Dropdown(
                choices=step_choices,
                value=step_choices[0] if step_choices else "",
                label="选择步骤",
                scale=3,
            )
            run_step_btn = gr.Button("▶ 执行此步骤", variant="secondary", scale=1)

        # ── 全流程执行区 ──
        gr.Markdown("### 🚀 全流程执行")
        run_all_btn = gr.Button("🎬 一键执行全流程（6 步）", variant="primary", size="lg")

        # ── 日志输出 ──
        pipeline_log = gr.Textbox(
            label="📜 执行日志",
            lines=20,
            max_lines=50,
            interactive=False,
        )

        # ── 步骤进度提示 ──
        progress_md = gr.Markdown(value="")

        # ── 事件绑定 ──

        channel_dropdown.change(
            fn=refresh_topic_choices,
            inputs=[channel_dropdown],
            outputs=[topic_dropdown],
        )

        run_step_btn.click(
            fn=run_single_step,
            inputs=[channel_dropdown, step_dropdown, topic_dropdown, schedule_check],
            outputs=[pipeline_log],
        )

        run_all_btn.click(
            fn=run_full_pipeline,
            inputs=[channel_dropdown, topic_dropdown, schedule_check],
            outputs=[pipeline_log],
        )

    return {
        "inputs": [channel_dropdown],
        "outputs": [topic_dropdown],
    }
