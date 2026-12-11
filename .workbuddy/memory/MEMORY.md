# MEMORY.md - 项目长期记忆

## 项目：youtube-channels

**类型**：YouTube 多频道矩阵自动化内容生产系统  
**语言**：Python，面向台湾繁体中文科普频道  
**状态**：完整实现，001/002/004 均已生成 MP4（截至 2026-06-04）

### compose_video.py 关键坑（2026-06-04 确认）
- **禁止出现重复函数名**：Python 会静默覆盖，修改全部无效。文件里曾有两个 `_get_ffmpeg_cmd()`
- **_FFMPEG_HARDCODED** 必须在模块顶部 ROOT 附近定义（硬编码绝对路径，uvicorn 子进程中 imageio_ffmpeg 不可靠）
- **load_shot_images()** 需过滤 <1KB 损坏文件，同编号只保留最大文件
- **load_topic()** 需动态加 pipeline_dir 到 sys.path（db.py 在 pipeline/ 不在根目录）
- **visual_prompt 为空** 是常见问题：LLM 把画面 prompt 混在 narration 的 `**画面：**` 后面，需正则提取

### 图片生成（2026-06-04 更新）
- Pollinations.ai 已返回 **402 Payment Required**（不再免费）
- SiliconFlow API Key 需更新（当前 Key 返回 401）
- 应急方案：`fix_004_placeholder.py` 用 ffmpeg 生成纯色占位图


### 技术栈
- AI 脚本生成：Anthropic Claude API
- TTS：Edge-TTS（免费）+ ffmpeg concat 合并（不用 pydub，因它需要 ffprobe）
- 视频合成：ffmpeg concat + subprocess（不用 moviepy/pydub，避免 ffprobe 依赖）
- 临时文件：统一放在 `ROOT/temp/` 下，不污染系统 Temp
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

### 图片生成服务（2026-05-13 更新）
- **默认**: Pollinations.ai (免费无需 Key)
  - URL: https://image.pollinations.ai/prompt/{prompt}
  - 支持中文 Prompt，自动翻译
  - 参数: width/height/model/seed/nologo
  - 模型默认 flux（质量好）
  - generate_images.py 支持 `--provider pollinations` / `siliconflow`
- SiliconFlow 作为备选: 需要 SILICONFLOW_API_KEY

### TTS 服务（2026-05-13 更新）
- **默认**: Edge-TTS (免费无需 Key)
  - 声音: zh-TW-HsiaoChenNeural（繁體中文女性）
  - 已安装 edge-tts 7.2.8
  - 注意: Edge-TTS 是异步的，synthesize_audio.py 用 ThreadPoolExecutor 兼容同步调用
  - 网络问题: speech.platform.bing.com 可能连不上，需要代理或重试
- Azure/ElevenLabs/OpenAI 作为备选

### FFmpeg 方案（2026-05-13 确定）
- 系统未装 ffmpeg 到 PATH，使用 imageio-ffmpeg 内置版本
- 路径: `Python39\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe`
- 注意: imageio-ffmpeg 不带 ffprobe，获取时长用 ffmpeg -i + 正则解析 Duration
- 所有 pipeline 文件中已统一用 `_get_ffmpeg_cmd()` 函数获取路径

### Windows 编码修复（2026-05-13）
- 所有 pipeline .py 文件头部加入:
  ```python
  import sys, io
  if sys.platform == "win32":
      sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
      sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
  ```
- Console 初始化用 `Console(force_terminal=True)` 避免重定向时崩溃
- 文件名中的冒号 `:` 需替换为 `-`（Windows 不允许）

### run_daily.py 完整流程（2026-05-14 更新）
- **7 步流程**: 选题→脚本→**图片**(新增)→配音→视频→上传→数据
- 用法: `python pipeline/run_daily.py --channel science-life --yes --step 2` (从脚本开始全自动)
- `--yes` 模式: 全自动无确认（CI/无人值守）
- `--step N`: 从第 N 步开始（断点续跑）

### DeepSeek 模型名（2026-05-14 更新）
- config.yaml 中 ai.model 必须用全名: `deepseek-v4-flash` 或 `deepseek-v4-pro`
- 旧名 `deepseek` 已不被 API 接受

### Python 3.9 兼容（2026-05-14）
- llm_provider.py 的 `list | dict` 类型注解需改为 `from typing import ...` 或去掉注解
- Python 3.9 不支持 `X | Y` 联合类型语法

### Console/UTF-8 导入冲突（2026-05-14 修复）
- 问题: run_daily.py 重定向 stdout 后，被导入模块再次包装 stdout 导致 "I/O on closed file"
- 解决: 所有 pipeline 模块改用条件包装（检查 encoding 是否已为 utf-8 再决定是否包装）
- Console 初始化统一用 `Console(force_terminal=True)`

### 全链路试跑结果（2026-05-13/14）✅ 成功
- 选题 001「為什麼睡覺時會突然抖一下」→ 4.24MB MP4 (77.3s)
- 选题 002「為什麼打哈欠會傳染」→ 10.0MB MP4 (run_daily.py --yes 全自动)
- 两条均完整跑通: 脚本(DeepSeek) → 图片(Pollinations) → 音频(Edge-TTS) → 视频(FFmpeg)

### parse_storyboard 修复（2026-05-13）
- `generate_images.py` 和 `synthesize_audio.py` 的解析循环均加入：遇到 `# Part 3/4` 停止
- `_flush` 中裁剪旁白里意外混入的 ` ---` 之后内容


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

### 文字+图片+语音+视频 全链路打通（2026-05-12 新增）
- **分镜脚本格式**：每个段落含 `旁白：` + `画面：`（英文 Prompt，供 FLUX.1 文生图）
- **文生图模块**：`pipeline/generate_images.py`，调用 SiliconFlow FLUX.1-schnell
  - API: POST https://api.siliconflow.cn/v1/image/generations
  - 模型: black-forest-labs/FLUX.1-schnell，4步推理，¥0.02/张
  - 输出: channels/{ch}/images/{topic_id}/ + storyboard.json
- **TTS 分段输出**：synthesize_audio.py 每个分镜独立保存音频到 audio/{topic_id}_shots/
- **视频合成新模式**：compose_video.py 自动检测 → 有分镜资源用图片模式，否则 fallback 到旧素材视频
  - compose_image_video(): 图片+音频→FFmpeg逐段合成→concat拼接
  - 简单版先跑通（静态图+音频），后续可升级 Ken Burns 推拉效果
- **Web API**：
  - Pipeline 步骤从6步扩展为7步（新增 images 步骤）
  - GET /api/channels/{ch}/topics/{id}/storyboard — 分镜预览
  - POST /api/channels/{ch}/topics/{id}/storyboard/regenerate-image/{idx} — 单张重生成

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
