---
name: gradio-web-ui
overview: 为 YouTube 多频道自动化生产系统添加 Gradio Web 界面，让用户通过浏览器点击按钮完成全部流水线操作，无需手动执行命令行。
design:
  architecture:
    framework: react
    component: shadcn
  styleKeywords:
    - Dark Dashboard
    - Cyberpunk Neon
    - Terminal-style Logs
    - Glassmorphism Cards
  fontSystem:
    fontFamily: Noto Sans
    heading:
      size: 24px
      weight: 700
    subheading:
      size: 18px
      weight: 600
    body:
      size: 14px
      weight: 400
  colorSystem:
    primary:
      - "#6366F1"
      - "#818CF8"
      - "#4F46E5"
    background:
      - "#0F0F1A"
      - "#1A1A2E"
      - "#16213E"
    text:
      - "#E2E8F0"
      - "#94A3B8"
      - "#64748B"
    functional:
      - "#22C55E"
      - "#EF4444"
      - "#F59E0B"
      - "#3B82F6"
todos:
  - id: create-log-capture
    content: 创建 web/log_capture.py 日志捕获工具
    status: completed
  - id: create-dashboard
    content: 创建 web/ui_dashboard.py 总览页组件
    status: completed
    dependencies:
      - create-log-capture
  - id: create-topics-ui
    content: 创建 web/ui_topics.py 选题管理页组件
    status: completed
    dependencies:
      - create-log-capture
  - id: create-pipeline-ui
    content: 创建 web/ui_pipeline.py 流水线操作页组件
    status: completed
    dependencies:
      - create-log-capture
  - id: create-app-entry
    content: 创建 web/app.py 主入口并整合所有 Tab 页
    status: completed
    dependencies:
      - create-dashboard
      - create-topics-ui
      - create-pipeline-ui
  - id: update-requirements
    content: 更新 requirements.txt 追加 gradio 依赖并创建 README
    status: completed
    dependencies:
      - create-app-entry
---

## 产品概述

为 YouTube 视频自动化生产项目添加 Gradio Web 界面，用户通过浏览器点击按钮即可操作全部 6 步流水线（选题生成、脚本生成、TTS配音、视频合成、上传、数据追踪），无需在命令行一个个执行文件。

## 核心功能

- **Dashboard 总览页**：显示频道配置信息、选题库状态统计、当前进行中的选题进度
- **分步操作页**：6 个独立操作面板，每步一个按钮触发执行，显示实时执行日志和结果
- **一键全流程**：勾选要执行的步骤后一键运行，自动串联流水线
- **选题管理**：查看选题列表、手动选择选题、修改选题状态
- **执行日志**：实时展示每步的运行输出（替代 rich console 输出）

## 技术栈

- **UI 框架**：Gradio 5.x（Python 原生 Web UI，与现有 pipeline 同语言，零前端构建）
- **后端**：直接 import 现有 pipeline 模块的核心函数，无需新增 API 层
- **日志捕获**：使用 `io.StringIO` + `contextlib.redirect_stdout/redirect_stderr` 捕获 rich console 输出，或直接用 Python logging 替代 rich 输出

## 实现方案

### 架构思路

新增一个 `web/app.py` 作为 Gradio 入口，通过 import 直接调用 pipeline 模块中已有的核心函数（`generate_topics()`, `generate_script()`, `synthesize_audio()`, `run_compose()`, `run_upload()`, `run_daily_report()`）。UI 层负责参数收集、执行触发、结果展示，不重复业务逻辑。

### 关键技术决策

1. **为什么选 Gradio 而非 Streamlit**：Gradio 对长耗时任务的异步支持更好（`gr.Progress` + generator），与 Python 函数直接绑定更自然，且依赖更轻量。

2. **日志捕获方案**：现有 pipeline 使用 `rich.console.Console` 输出。UI 中通过创建一个 `Console(file=StringIO())` 实例来捕获输出，每次 yield 更新到 Gradio 的 Markdown 组件中。不修改原有 pipeline 代码的输出方式。

3. **长耗时任务处理**：TTS 合成和视频合成可能耗时数分钟，使用 Gradio 的 generator 函数 + `gr.Progress` 实时反馈进度，避免浏览器超时。

4. **保持 CLI 兼容**：不修改任何现有 pipeline 文件的核心函数签名，仅新增 web 目录和入口文件。`run_daily.py` 仍可独立使用。

### 性能考虑

- 视频合成是最耗时步骤（可能 5-10 分钟），必须使用 Gradio 的 streaming/generator 模式，定期 yield 中间状态防止前端超时
- 选题库 YAML 文件读写操作很轻量（<1MB），无需缓存优化
- 多步串行执行时，每步完成后立即 yield 更新 UI 状态

## 目录结构

```
d:\code\youtube-channels\
├── web/
│   ├── app.py                  # [NEW] Gradio 主入口，启动 Web 界面
│   ├── ui_dashboard.py         # [NEW] Dashboard 总览页：频道信息、选题统计、进度概览
│   ├── ui_pipeline.py          # [NEW] 分步操作页：6步流水线独立按钮 + 一键全流程
│   ├── ui_topics.py            # [NEW] 选题管理页：选题列表浏览、状态筛选、手动选择
│   ├── log_capture.py          # [NEW] 日志捕获工具：重定向 rich Console 输出到 Gradio UI
│   └── README.md               # [NEW] Web 界面使用说明
├── requirements.txt            # [MODIFY] 追加 gradio>=5.0.0 依赖
└── pipeline/                   # 不修改现有文件
```

### 文件详细说明

- **web/app.py**：Gradio 应用主入口。创建 `gr.Blocks()` 布局，组织 Tab 页（Dashboard / Pipeline / Topics），加载频道配置，启动 `demo.launch()`。约 80 行。
- **web/ui_dashboard.py**：Dashboard 页面组件。读取频道 config.yaml 展示频道信息，读取 topics.yaml 统计各状态选题数量，展示当前进行中选题的进度条。约 120 行。
- **web/ui_pipeline.py**：核心操作页面。6 个步骤各一个按钮 + 参数输入（频道选择、选题ID、生成数量等），一个"一键全流程"按钮。每个按钮调用对应 pipeline 函数，结果通过 `gr.Markdown` 实时展示。约 250 行。
- **web/ui_topics.py**：选题管理页面。用 `gr.Dataframe` 展示选题列表，支持按状态筛选，点击行选中选题，状态修改按钮。约 100 行。
- **web/log_capture.py**：日志捕获工具类。创建 `StringIO` 缓冲区 + `Console(file=buffer)` 实例，提供 `get_output()` 方法读取缓冲区内容供 Gradio 展示。约 60 行。
- **web/README.md**：启动方式（`python web/app.py`）、端口配置、使用说明。
- **requirements.txt**：追加 `gradio>=5.0.0`。

## 关键代码结构

```python
# web/log_capture.py - 日志捕获核心接口
class LogCapture:
    def __init__(self) -> None: ...
    def get_console(self) -> Console: ...          # 返回绑定 StringIO 的 rich Console
    def get_output(self) -> str: ...               # 获取当前缓冲区内容
    def clear(self) -> None: ...                   # 清空缓冲区

# web/ui_pipeline.py - 步骤执行函数签名
def run_step_topics(channel: str, count: int) -> Generator[tuple[str, str], None, None]: ...
def run_step_script(channel: str, topic_id: str) -> Generator[tuple[str, str], None, None]: ...
def run_step_audio(channel: str, topic_id: str) -> Generator[tuple[str, str], None, None]: ...
def run_step_video(channel: str, topic_id: str) -> Generator[tuple[str, str], None, None]: ...
def run_step_upload(channel: str, topic_id: str, schedule: bool) -> Generator[tuple[str, str], None, None]: ...
def run_step_analytics(channel: str) -> Generator[tuple[str, str], None, None]: ...
def run_full_pipeline(channel: str, steps: list[int], topic_id: str) -> Generator[tuple[str, str], None, None]: ...
```

## 设计风格

采用深色系科技感 Dashboard 风格，与 YouTube 视频制作的主题契合。整体布局为左侧 Tab 导航 + 右侧内容区，三个主 Tab：Dashboard、Pipeline、Topics。

## 页面规划

### Tab 1: Dashboard（总览）

- **频道信息卡片**：显示频道名称、Handle、赛道、语言、发布频率
- **选题库状态统计**：6 个状态（pending/scripting/producing/scheduled/published/archived）的数量，用横向条形图或彩色数字块展示
- **当前进行中选题**：显示状态非 pending/published 的选题，带进度条标识所处步骤
- **快捷操作区**：一键全流程大按钮 + 频道选择下拉框

### Tab 2: Pipeline（流水线操作）

- **6 步流水线可视化**：横向步骤条，已完成步骤绿色、当前步骤蓝色闪烁、未执行灰色
- **参数输入区**：频道选择、选题ID 输入、生成数量等
- **6 个操作按钮**：每步一个执行按钮，点击后按钮变 Loading 状态
- **执行日志区**：底部大文本区域，实时滚动显示执行输出，深色背景绿色文字（终端风格）

### Tab 3: Topics（选题管理）

- **选题数据表**：gr.Dataframe 展示 ID / 选题 / 分类 / 潜力 / 状态 / 创建日期
- **状态筛选下拉框**：按状态过滤选题
- **操作按钮**：选中某行后可执行"生成脚本"、"改状态"等快捷操作

## Agent Extensions

### Skill

- **YouTube Analytics**：在 Dashboard 页面展示频道数据时，可调用此 skill 获取 YouTube 频道统计信息（订阅数、总播放量等），丰富总览页数据