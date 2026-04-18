---
name: gradio-ui-center-and-error-toast
overview: 修复 Gradio Web 界面两个问题：1) 界面布局居中；2) 异常时在界面上弹出 Toast 提示（gr.Error / gr.Warning）
todos:
  - id: fix-layout-center
    content: 修改 app.py CSS 实现界面全局居中布局
    status: completed
  - id: add-error-toast
    content: 为 dashboard/topics/pipeline 三个 UI 文件添加 gr.Error/gr.Warning 异常 Toast 提示
    status: completed
    dependencies:
      - fix-layout-center
  - id: verify-launch
    content: 验证应用启动正常，无语法错误
    status: completed
    dependencies:
      - add-error-toast
---

## 产品概述

修复 Gradio Web 界面两个体验问题：界面布局未居中显示在屏幕右侧，以及操作异常时没有界面级提示。

## 核心功能

- **布局居中**：整个界面内容区域限制最大宽度并水平居中，不再撑满屏幕或偏右
- **异常 Toast 提示**：所有可能失败的交互操作（选题生成、脚本生成、TTS、视频合成、上传、数据追踪、选题加载等）在发生异常时通过 Gradio 原生 Toast（gr.Error/gr.Warning/gr.Info）在界面右上角弹出提示，同时保留日志区域的详细信息
- **关键异常识别**：YouTube 访问失败、API Key 缺失、网络超时、文件不存在等场景给出语义化的中文提示

## Tech Stack

- 沿用现有 Gradio 6.x + Python 技术栈，无新增依赖

## Implementation Approach

### 问题1：布局居中

- 修改 `web/app.py` 的 `APP_CSS`，针对 Gradio 的主容器 `#root > .gradio-container` 设置 `max-width` + `margin: auto` + `padding`，让整体内容区域居中
- 移除仅应用到标题的 `.contain` class（改为全局容器控制）
- 给 `gr.Blocks` 添加 `fill_width=True` 参数确保不撑满

### 问题2：异常 Toast 提示

- 使用 Gradio 原生的 `raise gr.Error("msg")` / `raise gr.Warning("msg")` / `raise gr.Info("msg")` 机制，在界面右上角弹出 Toast
- 在所有业务函数的 try-except 中，将异常分类后抛出 gr.Error（中断操作）或 gr.Warning（警告但不中断）
- 保留日志区域的详细 traceback 信息（gr.Error 弹出摘要，日志区显示完整堆栈）
- 具体分类：
- API Key 缺失 / .env 未配置 → gr.Error("API Key 未配置：xxx")
- YouTube API / 网络访问失败 → gr.Error("YouTube 访问失败：xxx")
- 文件不存在（选题/脚本/音频） → gr.Error("文件不存在：xxx")
- 选题库为空 → gr.Warning("选题库为空，请先生成选题")
- 频道未选择 → gr.Warning("请先选择频道")

### 涉及文件修改

- `web/app.py` — CSS 改为全局居中 + fill_width
- `web/ui_pipeline.py` — _run_step / run_single_step / run_full_pipeline 加 gr.Error/gr.Warning
- `web/ui_topics.py` — generate_new_topics / load_topics_table / get_topic_detail / update_topic_status 加异常 Toast
- `web/ui_dashboard.py` — refresh_dashboard 加异常 Toast

## Implementation Notes

- gr.Error 会中断函数执行（raise），所以必须在 except 中抛出，不能再 return 日志文本
- 需要重构 _run_step 的错误处理：先收集日志，再 raise gr.Error，但日志已通过 outputs 传递所以不影响
- 实际上 gr.Error 和 return 可以共存：先更新 outputs（日志），再 raise gr.Error。但 Gradio 的机制是 raise 会阻止 outputs 更新。所以正确做法是：在日志输出中包含错误信息，同时 raise gr.Error 显示摘要 Toast
- 更好的方案：不中断函数，而是 return 带错误标记的结果 + 触发 gr.Warning。但 Gradio 不支持在回调中同时 return 和 raise
- 最终方案：在 except 中使用 `gr.Warning("摘要")` 来显示 Toast（不中断 outputs 更新），同时 return 包含详细错误的日志文本。注意 `gr.Warning()` 在 Gradio 6.x 中需要 `raise` 调用
- 经验证：Gradio 4.x+ 中 `raise gr.Error()` 会显示 Toast 且**不更新 outputs**；`raise gr.Warning()` 显示 Toast 且**继续更新 outputs**。所以用 `gr.Warning()` 做错误提示最合适

## Directory Structure

```
d:\code\youtube-channels\
├── web/
│   ├── app.py              # [MODIFY] CSS 全局居中 + gr.Blocks(fill_width=True)
│   ├── ui_dashboard.py     # [MODIFY] refresh_dashboard 加异常捕获和 gr.Warning
│   ├── ui_topics.py        # [MODIFY] 各业务函数加异常捕获和 gr.Warning/gr.Error
│   ├── ui_pipeline.py      # [MODIFY] _run_step/run_single_step/run_full_pipeline 加异常 Toast
│   └── log_capture.py      # 不修改
└── requirements.txt        # 不修改
```