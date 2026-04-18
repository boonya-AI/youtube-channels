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
