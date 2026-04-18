---
name: html-frontend-rewrite
overview: 用纯 HTML/CSS/JS 前端 + FastAPI 后端替换 Gradio，实现完全可控、可调试的 Web 管理界面。前端深色科技感风格，后端复用现有 pipeline 业务逻辑。
design:
  architecture:
    framework: html
  styleKeywords:
    - Dark Dashboard
    - Glassmorphism Cards
    - Cyberpunk Neon
    - Terminal-style Logs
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
  - id: create-fastapi-backend
    content: 创建 web/api.py FastAPI 后端（8 个 API 端点 + SSE + 静态文件挂载）
    status: completed
  - id: create-html-frontend
    content: 创建 web/static/index.html 单页应用（3 Tab + Tailwind + Vanilla JS + SSE 日志）
    status: completed
    dependencies:
      - create-fastapi-backend
  - id: update-requirements
    content: 更新 requirements.txt 追加 fastapi + uvicorn + sse-starlette
    status: completed
    dependencies:
      - create-fastapi-backend
  - id: verify-launch
    content: 验证启动：uvicorn web.api:app + 浏览器访问 + API 文档
    status: completed
    dependencies:
      - create-html-frontend
      - update-requirements
---

## 产品概述

用 FastAPI + 纯 HTML/CSS/JS 替代 Gradio Web 界面。Gradio 灵活度不够、CSS 改起来费劲、调试不便，改为前后端分离架构：Python 只做后端 API，前端完全可控可调试。

## 核心功能

- **FastAPI 后端**：RESTful API 复用现有 pipeline 模块全部业务逻辑
- **纯 HTML 前端**：Tailwind CSS CDN + Vanilla JS，单文件零构建，浏览器 F12 直接调试
- **SSE 实时日志**：长耗时操作（TTS/视频合成）通过 Server-Sent Events 实时推送
- **异常 Toast 提示**：所有操作错误在界面上弹出语义化中文提示（YouTube 访问失败、API Key 缺失等）
- **深色科技感 Dashboard**：玻璃态卡片 + 终端风格日志区
- **3 个 Tab 页**：总览 / 选题管理 / 流水线，功能与 Gradio 版完全对等

## 技术栈

- **后端**：FastAPI + uvicorn（轻量、原生 async、自带 OpenAPI 文档、SSE 原生支持）
- **前端**：纯 HTML + Tailwind CSS CDN + Vanilla JS（零构建、零 npm 依赖）
- **实时通信**：SSE（Server-Sent Events），单向推送足够，浏览器原生 EventSource
- **保留 Gradio**：不删除现有 Gradio 文件，新增独立入口

## 实现方案

### 架构设计

前后端完全分离：

- `web/api.py` — FastAPI 应用，挂载静态文件目录 + REST API + SSE 端点
- `web/static/index.html` — 单页应用，所有 HTML/CSS/JS 在一个文件中
- API 通过 import 直接调用 pipeline 模块（与 Gradio 版调用方式相同）
- SSE 端点使用 `StreamingResponse` + generator 实时推送日志

### API 设计

```
GET  /api/channels                        — 列出频道
GET  /api/channels/{name}/config          — 频道配置
GET  /api/channels/{name}/topics          — 选题列表（?status=pending）
GET  /api/channels/{name}/topics/{id}     — 选题详情
POST /api/channels/{name}/topics/generate — 生成选题（body: {count: 30}）
PATCH /api/channels/{name}/topics/{id}    — 更新选题状态（body: {status: "scripting"}）
POST /api/pipeline/step                   — 执行单步（SSE，body: {channel, step, topic_id, schedule}）
POST /api/pipeline/full                   — 执行全流程（SSE，body: {channel, topic_id, schedule}）
```

### 关键技术决策

1. **FastAPI vs Flask**：原生 async（SSE 必需）、自带 OpenAPI 文档方便调试、类型提示自动校验参数
2. **单 HTML 文件**：项目规模仅 3 个 Tab，单文件零构建最简
3. **SSE vs WebSocket**：单向推送足够，SSE 比 WebSocket 简单，浏览器原生 EventSource API
4. **SSE 日志格式**：每条消息 `data: {"type":"log"|"done"|"error", "text":"..."}` JSON，前端按 type 渲染
5. **异常处理**：HTTP status code + JSON error body 返回，前端弹出对应颜色 Toast

### 性能考虑

- SSE 连接操作完成后自动关闭，不长时间占用
- pipeline 操作在后台线程执行（`asyncio.to_thread`），不阻塞事件循环
- 前端直接 DOM 操作，3 个 Tab 切换无性能问题

## 目录结构

```
d:\code\youtube-channels\
├── web/
│   ├── api.py                  # [NEW] FastAPI 后端：REST API + SSE + 静态文件挂载
│   ├── static/
│   │   └── index.html          # [NEW] 单页应用：HTML + Tailwind CSS CDN + Vanilla JS
│   ├── app.py                  # [KEEP] Gradio 入口，不删除
│   ├── ui_dashboard.py         # [KEEP] Gradio 组件
│   ├── ui_topics.py            # [KEEP] Gradio 组件
│   ├── ui_pipeline.py          # [KEEP] Gradio 组件
│   └── log_capture.py          # [KEEP] 日志捕获，SSE 复用
├── requirements.txt            # [MODIFY] 追加 fastapi, uvicorn, sse-starlette
└── pipeline/                   # 不修改
```

### 文件详细说明

- **web/api.py**（约 300 行）：FastAPI 应用。定义 8 个 API 端点，挂载 `static/` 目录，SSE 端点用 `StreamingResponse` + generator 推送日志。复用 `log_capture.py` 捕获 pipeline 输出。pipeline 操作用 `asyncio.to_thread()` 包装为异步。启动方式 `uvicorn web.api:app`。
- **web/static/index.html**（约 600 行）：完整单页应用。Tailwind CSS CDN 深色主题，3 个 Tab 页（总览/选题管理/流水线），fetch() 调 API，EventSource 处理 SSE，自定义 Toast 组件，终端风格日志区（深色背景+等宽字体+自动滚动）。
- **requirements.txt**：追加 `fastapi>=0.110.0`、`uvicorn[standard]>=0.29.0`、`sse-starlette>=2.0.0`。

## 设计风格

深色科技感 Dashboard，与 YouTube 视频制作主题契合。整体为单页应用，顶部导航栏 + 3 个 Tab 内容区。

## 页面规划

### 顶部导航栏（固定）

- 左侧：Logo + 标题 "YouTube 频道自动化生产系统"
- 中间：3 个 Tab 按钮（总览 / 选题管理 / 流水线），当前 Tab 高亮
- 右侧：频道选择下拉框（全局），全局状态指示灯

### Tab 1: 总览

- **状态统计卡片行**：6 个玻璃态卡片，各选题状态数量+emoji，横向排列
- **频道配置面板**：左半区，玻璃态卡片展示频道信息、AI配置、TTS配置
- **热门选题面板**：右半区，Top 5 pending 选题表格
- **待办事项面板**：底部，彩色标记待办列表

### Tab 2: 选题管理

- **顶部操作栏**：状态筛选下拉框 + 加载按钮 + 生成区（数量输入+生成按钮）
- **生成日志区**：折叠式终端风格日志框
- **选题数据表**：全宽表格，ID/选题/分类/潜力/状态/日期，行可点击选中
- **底部操作区**：左侧选题详情面板，右侧状态变更表单

### Tab 3: 流水线

- **参数区**：频道选择+选题下拉框+排期勾选
- **步骤可视化**：横向 6 步进度条，步骤名称+emoji
- **操作按钮行**：6 个单步按钮 + 1 个全流程大按钮
- **日志输出区**：全宽终端风格黑底绿字日志框，自动滚动，操作中显示进度动画

## Agent Extensions

### Skill

- **ffmpeg-video-editor**: 用于验证视频合成步骤的 FFmpeg 命令参数是否正确

### SubAgent

- **code-explorer**: 搜索 pipeline 模块中所有公开函数签名，确保 API 端点正确调用