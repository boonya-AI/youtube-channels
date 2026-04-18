# 新频道启动指南

## 概述

本指南帮助你从零开始启动一个新的 YouTube 科普频道，完整流程约需 30 分钟配置，之后可以全自动运行。

---

## Step 0：环境准备

### 安装依赖

```bash
pip install -r requirements.txt
```

### 安装 FFmpeg（视频合成必需）

```bash
# Windows (推荐 scoop)
scoop install ffmpeg

# 或者 winget
winget install FFmpeg

# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt install ffmpeg
```

验证安装：
```bash
ffmpeg -version
```

### 配置环境变量

复制 `.env.example` 为 `.env` 并填入：

```bash
cp .env.example .env
```

```env
# Anthropic（脚本生成，必填）
ANTHROPIC_API_KEY=sk-ant-...

# TTS（三选一，根据 config.yaml 中的 tts.provider）
ELEVENLABS_API_KEY=...    # elevenlabs
OPENAI_API_KEY=sk-...     # openai
AZURE_SPEECH_KEY=...      # azure
AZURE_SPEECH_REGION=eastasia

# 视频素材（建议两个都配置）
PEXELS_API_KEY=...
PIXABAY_API_KEY=...
```

---

## Step 1：创建频道目录

```bash
# 复制模板
cp -r template channels/my-channel-name

# 目录结构
channels/my-channel-name/
├── config.yaml          # 需要修改
├── topics/
│   └── topics.yaml      # 初始选题（可为空）
```

---

## Step 2：配置 config.yaml

打开 `channels/my-channel-name/config.yaml`，必须填写的字段：

```yaml
channel:
  name: "你的频道名"          # 显示名称
  handle: "@your-handle"     # YouTube @handle
  language: "zh-TW"          # zh-TW / zh-CN / en

tts:
  provider: "elevenlabs"     # 你使用的 TTS 服务
  voice_id: "..."            # 声音 ID
```

### 获取 ElevenLabs Voice ID
1. 登录 elevenlabs.io
2. 进入 Voice Library，选择繁体中文声音
3. 复制 Voice ID 填入 config.yaml

### 获取 OpenAI TTS Voice
可用值：`nova`（女声）、`alloy`、`echo`、`fable`、`onyx`（男声）、`shimmer`

### 获取 Azure TTS Voice
繁体中文推荐：`zh-TW-HsiaoChenNeural`（女）或 `zh-TW-YunJheNeural`（男）

---

## Step 3：配置 YouTube API

### 3.1 创建 Google Cloud 项目

1. 访问 https://console.cloud.google.com/
2. 创建新项目（或选择现有项目）
3. 启用 **YouTube Data API v3**

### 3.2 创建 OAuth2 凭据

1. 进入「API 和服务」→「凭据」
2. 点击「创建凭据」→「OAuth 客户端 ID」
3. 应用类型选择「桌面应用程序」
4. 下载 JSON 文件，保存为：
   ```
   channels/my-channel-name/credentials.json
   ```

### 3.3 首次授权

首次运行上传命令时，会自动打开浏览器进行授权：

```bash
python pipeline/upload.py --channel my-channel-name --topic-id 001
```

授权完成后，`token.json` 会自动生成，后续无需重复授权。

---

## Step 4：准备素材库（可选）

```bash
# 放入背景音乐
shared/music/           # MP3/WAV，无版权或 CC0

# 放入字幕字体
shared/fonts/NotoSansCJK-Bold.ttf

# 本地视频素材（可选，没有会从 Pexels/Pixabay 自动下载）
shared/stock_footage/   # MP4/MOV，建议 1080p
```

---

## Step 5：生成第一批选题

```bash
python pipeline/generate_topics.py --channel my-channel-name --count 30
```

---

## Step 6：开始每日生产

```bash
# 完整流程（分步确认）
python pipeline/run_daily.py --channel my-channel-name

# 或分步执行
python pipeline/generate_script.py --channel my-channel-name        # 生成脚本
python pipeline/synthesize_audio.py --channel my-channel-name       # 配音
python pipeline/compose_video.py --channel my-channel-name --topic-id 001  # 合成视频
python pipeline/upload.py --channel my-channel-name --topic-id 001  # 上传
python pipeline/analytics.py --channel my-channel-name --report daily  # 数据追踪
```

---

## 目录结构（运行后）

```
channels/my-channel-name/
├── config.yaml
├── credentials.json      # YouTube OAuth2（不提交 Git）
├── token.json            # OAuth2 token（自动生成，不提交 Git）
├── topics/
│   └── topics.yaml       # 选题数据库
├── scripts/
│   └── 001_xxx.md        # 生成的脚本
├── audio/
│   ├── 001.mp3           # 配音
│   └── 001_timeline.json # 时间轴
├── videos/
│   ├── 001.mp4           # 合成视频
│   └── 001_thumb.jpg     # 缩略图
└── analytics/
    ├── daily_report.yaml # 每日数据快照
    └── weekly/           # 周报
        └── week_2026-04-17.md
```

---

## 常见问题

**Q: FFmpeg 找不到？**
A: 确保 FFmpeg 已安装并在系统 PATH 中。重启终端后再试。

**Q: TTS 合成很慢？**
A: ElevenLabs 有免费额度限制。OpenAI TTS-1-HD 性价比更高，建议批量使用。

**Q: 视频素材质量不好？**
A: 在 `shared/stock_footage/` 放入本地素材，或提升 Pexels/Pixabay 的关键词精准度。

**Q: YouTube 授权失败？**
A: 删除 `token.json` 重新授权。确保 Google Cloud 项目中已添加测试用户（OAuth 同意屏幕）。

**Q: 如何管理多个频道？**
A: 每个频道对应 `channels/` 下的一个子目录，独立配置和凭据。运行时通过 `--channel` 参数切换。
