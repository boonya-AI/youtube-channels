# MEMORY.md - 项目长期记忆

## 项目：youtube-channels

**类型**：YouTube 多频道矩阵自动化内容生产系统  
**语言**：Python，面向台湾繁体中文科普频道  
**状态**：完整实现（截至 2026-04-17）

### 技术栈
- AI 脚本生成：Anthropic Claude API
- TTS：支持 ElevenLabs / OpenAI / Azure，config.yaml 切换
- 视频合成：moviepy + FFmpeg
- 素材：Pexels + Pixabay API
- 上传：YouTube Data API v3 + OAuth2
- 终端美化：rich

### 用户偏好
- 分步确认模式（run_daily.py 每步 Y/N 确认）
- 全部三种 TTS 都要支持
- 素材双源（Pexels + Pixabay）

### 关键路径
```
generate_topics.py → generate_script.py → synthesize_audio.py
→ compose_video.py → upload.py → analytics.py
（run_daily.py 统一编排）
```

### LLM 多模型支持（2026-04-18 新增）
- 抽象层：`pipeline/llm_provider.py`
- 支持 5 种 Provider：anthropic / openai / deepseek / siliconflow / google
- 通过环境变量 `LLM_PROVIDER` 切换（默认 anthropic）
- 各 Provider 需要对应的环境变量：ANTHROPIC_API_KEY / OPENAI_API_KEY / DEEPSEEK_API_KEY / SILICONFLOW_API_KEY / GOOGLE_API_KEY
- generate_topics.py 和 generate_script.py 已改用 llm_provider，不再直接 import anthropic
- OpenAI 兼容接口支持自定义 base_url（OPENAI_BASE_URL / DEEPSEEK_BASE_URL）

### 配置管理（2026-04-18 新增）
- Web 端「设置」Tab 提供 4 个配置分区：AI 大模型 / TTS 语音 / 视频素材 / YouTube 授权
- 配置 API：`GET/PUT /api/settings`
- API Key 存 .env 文件，TTS 配置存 config.yaml
- YouTube OAuth Web 流程：`/api/youtube/auth/{channel}` → `/api/youtube/callback`
- 合并了 upload 和 analytics 的 OAuth Scopes（upload + readonly + analytics.readonly）

### 关键约定
- ROOT = Path(__file__).parent.parent
- 频道目录：channels/{channel-name}/
- 选题状态流：pending→scripting→producing→scheduled→published
- 脚本格式：Part 1（标题）/ Part 2（脚本）/ Part 3（描述）/ Part 4（标签）
- Web 界面：FastAPI + 原生 HTML（替代 Gradio，更灵活可调试）
- 启动方式：`C:\Users\boonya\AppData\Local\Programs\Python\Python39\Scripts\uvicorn.exe web.api:app --port 7860`
  （注意：系统有 Python 3.9 和 3.14 两个环境，fastapi/uvicorn 装在 3.9，必须用 3.9 的 uvicorn）
- API 文档：http://localhost:7860/docs

### 前端布局约定（2026-04-18 更新）
- 布局不使用内联 style，统一用 CSS 类：`.layout`（容器）、`.grid-6`（6列）、`.grid-2`（双栏等宽）、`.grid-21`（2:1双栏）、`.steps-grid`（步骤卡片）
- `html, body` 设有 `min-width: 960px; overflow-x: auto`，防止浏览器窗口过窄时布局塌陷

### 前端组件化结构（2026-04-18 新增）
- **CSS 分离**：`web/static/css/style.css`（所有样式）
- **JavaScript 分离**：`web/static/js/app.js`（动态组件加载 + 业务逻辑）
- **HTML 组件**：`web/static/components/`
  - `nav.html`：顶部导航栏（频道选择器 + 状态灯）
  - `tabnav.html`：Tab 切换按钮
  - `dashboard.html`：总览面板（状态卡片 + 频道配置 + 热门选题）
  - `topics.html`：选题管理（生成、列表、详情、状态变更）
  - `pipeline.html`：流水线执行（步骤卡片 + 日志）
- **入口文件**：`web/static/index.html`（骨架容器 + 资源引用）
- **动态加载机制**：
  - `loadComponent(containerId, path)`：异步加载组件 HTML
  - `switchTab(name)`：切换时加载对应组件并初始化
  - `loadAllComponents()`：初始加载导航和默认面板
- **静态资源路径**：所有组件通过 `/static/components/` 访问
