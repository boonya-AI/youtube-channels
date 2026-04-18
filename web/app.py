"""
YouTube 多频道自动化生产系统 — Gradio Web 界面

启动方式：
    python web/app.py
    python web/app.py --port 8080
    python web/app.py --share     # 生成公网链接

访问地址：
    http://localhost:7860 （默认）
"""

import argparse
import sys
from pathlib import Path

import gradio as gr

ROOT = Path(__file__).parent.parent

# 确保 web 目录可 import
sys.path.insert(0, str(ROOT / "web"))

from ui_dashboard import build_dashboard_tab, refresh_dashboard
from ui_pipeline import build_pipeline_tab, refresh_topic_choices
from ui_topics import build_topics_tab, load_topics_table

# ── 全局主题 & 样式 ──

APP_THEME = gr.themes.Soft(
    primary_hue="blue",
    secondary_hue="cyan",
    neutral_hue="slate",
)

APP_CSS = """
    /* 全局居中：限制 Gradio 主容器宽度并居中 */
    .gradio-container {
        max-width: 1200px !important;
        margin-left: auto !important;
        margin-right: auto !important;
        padding-left: 24px !important;
        padding-right: 24px !important;
    }
    footer { display: none !important; }
    .markdown-text { font-size: 14px; }
"""


def create_app() -> gr.Blocks:
    """创建 Gradio 应用。"""

    with gr.Blocks(
        title="YouTube 频道自动化生产系统",
    ) as app:

        # ── 顶部标题 ──
        gr.Markdown(
            """
            # 🎬 YouTube 频道自动化生产系统
            > 一站式管理选题生成、脚本创作、配音合成、视频制作、上传发布全流程
            """,
        )

        # ── 三个 Tab 页 ──
        with gr.Tabs():
            with gr.Tab("📊 总览"):
                dashboard_components = build_dashboard_tab()

            with gr.Tab("💡 选题管理"):
                topics_components = build_topics_tab()

            with gr.Tab("🎬 流水线"):
                pipeline_components = build_pipeline_tab()

        # ── 底部信息 ──
        gr.Markdown(
            """
            ---
            💡 **使用提示**：
            - 前提：保证可以访问www.youtube.com 可能需要VPN
            - 首次使用请先在「选题管理」生成选题
            - 执行流水线前确保 `.env` 中已配置所需 API Key
            - 长时间操作（TTS 合成、视频合成）请耐心等待日志输出
            - 也可以继续使用命令行：`python pipeline/run_daily.py --channel science-life`
            """
        )

        # ── 页面加载时自动刷新各 Tab ──
        # Dashboard: 刷新频道状态、配置、热门选题、待办
        app.load(
            fn=refresh_dashboard,
            inputs=dashboard_components["inputs"],
            outputs=dashboard_components["outputs"],
        )

        # Topics: 加载选题列表
        app.load(
            fn=load_topics_table,
            inputs=topics_components["inputs"],
            outputs=topics_components["outputs"],
        )

        # Pipeline: 刷新选题下拉框
        app.load(
            fn=refresh_topic_choices,
            inputs=pipeline_components["inputs"],
            outputs=pipeline_components["outputs"],
        )

    return app


def main():
    parser = argparse.ArgumentParser(description="YouTube 频道自动化生产系统 — Web 界面")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0）")
    parser.add_argument("--port", type=int, default=7860, help="监听端口（默认 7860）")
    parser.add_argument("--share", action="store_true", help="生成公网分享链接")
    parser.add_argument("--debug", action="store_true", help="开启调试模式")
    args = parser.parse_args()

    app = create_app()

    print(f"""
    ╔══════════════════════════════════════════════╗
    ║  🎬 YouTube 频道自动化生产系统 — Web 界面    ║
    ╠══════════════════════════════════════════════╣
    ║  地址: http://localhost:{args.port:<5}               ║
    ║  分享: {"是" if args.share else "否":<6}                              ║
    ║  调试: {"是" if args.debug else "否":<6}                              ║
    ╚══════════════════════════════════════════════╝
    """)

    app.launch(
        server_name=args.host,
        server_port=args.port,
        share=args.share,
        debug=args.debug,
        inbrowser=True,
        theme=APP_THEME,
        css=APP_CSS,
    )


if __name__ == "__main__":
    main()
