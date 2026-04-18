---
name: youtube-channels-full-pipeline
overview: 实现 YouTube 频道自动化流水线的全部缺失模块，包括 TTS 配音合成、视频合成、YouTube 上传、数据追踪、每日自动化入口、频道实例和文档。
todos:
  - id: synthesize-audio
    content: 实现 synthesize_audio.py：解析脚本段落标记，路由三路 TTS，生成音频+时间轴JSON
    status: completed
  - id: compose-video
    content: 实现 compose_video.py：素材搜索+字幕渲染+音频混流，输出MP4和缩略图
    status: completed
    dependencies:
      - synthesize-audio
  - id: upload-youtube
    content: 实现 upload.py：OAuth2授权+YouTube API上传+SEO元数据+状态更新
    status: completed
  - id: analytics
    content: 实现 analytics.py：每日数据追踪+爆款检测+周报生成
    status: completed
    dependencies:
      - upload-youtube
  - id: run-daily
    content: 实现 run_daily.py：分步确认式编排全流水线，支持断点续跑
    status: completed
    dependencies:
      - synthesize-audio
      - compose-video
      - upload-youtube
      - analytics
  - id: channel-and-docs
    content: 创建 channels/science-life/ 实例、shared/ 目录、docs/ 文档，更新 requirements.txt
    status: completed
---

## 产品概述

YouTube 多频道矩阵自动化内容生产系统，基于 AI 流水线实现从选题到发布的全链路自动化。用户选择"全部实现"且"分步执行"模式。

## 核心功能

1. **TTS 配音合成**：支持 ElevenLabs/OpenAI/Azure 三种 TTS 服务，通过 config.yaml 切换，将脚本分段合成语音并合并
2. **视频合成**：基于 moviepy + FFmpeg，将配音、Pexels/Pixabay 素材、字幕、BGM 合成为完整视频
3. **YouTube 自动上传**：通过 YouTube Data API v3 上传视频（含标题、描述、标签、缩略图、排期发布）
4. **数据追踪**：每日追踪视频播放量，生成周报，检测爆款视频
5. **分步执行入口**：run_daily.py 按步骤引导用户完成选题→脚本→配音→合成→上传全流程，每步需确认才继续
6. **频道实例**：创建 channels/science-life/ 参考频道目录及配置
7. **项目文档**：策略手册、内容公式、启动指南

## 技术栈

- **语言**：Python 3.10+
- **AI**：Anthropic Claude API（选题 + 脚本生成）
- **TTS**：ElevenLabs API / OpenAI TTS API / Azure Cognitive Services Speech SDK
- **视频合成**：moviepy + FFmpeg（视频剪辑、字幕渲染、音频混流）
- **素材搜索**：Pexels API + Pixabay API
- **上传**：Google YouTube Data API v3 + OAuth2
- **数据存储**：YAML 文件（选题数据库、频道配置）
- **终端交互**：rich（美化输出 + 确认提示）
- **配置管理**：python-dotenv + PyYAML

## 实现方案

### 整体策略

遵循已有代码的架构模式（ROOT 常量、load_config、rich console、argparse CLI），逐一实现 6 个缺失模块。每个 pipeline 脚本独立可运行，同时可被 run_daily.py 编排调用。

### synthesize_audio.py 设计

- 解析脚本中的 `[SEGMENT]` / `[HOOK]` / `[CTA]` 标记，将脚本拆分为段落
- 根据 `config.tts.provider` 路由到对应 TTS 客户端
- **ElevenLabs**：使用 requests 调用 `/text-to-speech/{voice_id}` 端点，支持 SSML 调整语速
- **OpenAI**：使用 openai 库的 `audio.speech.create()` 方法
- **Azure**：使用 `azure.cognitiveservices.speech` SDK
- 每段生成单独音频，再用 pydub 拼接并导出最终 WAV/MP3
- 输出文件保存到 `channels/{channel}/audio/{topic_id}.mp3`
- 同步生成时间轴 JSON（每段起止时间戳），供视频合成使用

### compose_video.py 设计

- 读取脚本、音频、时间轴 JSON
- 根据脚本中的 `[B-ROLL 建议]` 提取关键词，搜索 Pexels/Pixabay 素材
- 使用 moviepy 构建 Composition：背景素材 + 音频轨 + 字幕层 + BGM
- 字幕渲染：从 config.video.subtitles 读取字体/大小/颜色/位置，使用 moviepy TextClip
- BGM：从 config.video.bgm.source 目录随机选取，音量按 config 设定
- 输出 MP4 保存到 `channels/{channel}/videos/{topic_id}.mp4`
- 同时生成缩略图（从视频中截取关键帧或 Pillow 合成）

### upload.py 设计

- 使用 Google OAuth2 进行 YouTube 授权（credentials.json → token.json）
- 调用 YouTube Data API v3 的 `videos.insert` 上传视频
- 设置标题（从脚本解析3个备选取第一个）、描述、标签
- 如果 config 中设置了排期发布时间，设置 `publishAt` 参数
- 上传完成后更新选题状态为 `published`，记录 `video_id` 和 `published_at`

### analytics.py 设计

- 调用 YouTube Data API v3 的 `videos.list` 获取频道所有视频统计数据
- 将每日数据追加到 `channels/{channel}/analytics/daily_report.yaml`
- 检测爆款：播放量超过 `config.analytics.alert_viral_threshold` 时输出警告
- 生成周报：汇总本周播放量、新增订阅、最佳视频等

### run_daily.py 设计

- 分步执行模式：每步执行前用 `rich.prompt.Confirm` 等待用户确认
- 步骤流程：检查选题 → 生成脚本 → 生成配音 → 合成视频 → 上传 → 追踪数据
- 支持 `--step` 参数跳到指定步骤（用于断点续跑）
- 每步完成后输出摘要信息，便于用户决策

## 实现注意事项

- Windows 路径兼容：使用 `Path` 对象，FFmpeg 路径需要处理
- moviepy 在 Windows 上需要 FFmpeg 已安装并在 PATH 中，需检测并提示
- YouTube OAuth2 首次运行需要浏览器交互授权，需处理 token 刷新逻辑
- TTS API 调用需要错误重试和速率限制处理
- 素材下载需要临时目录管理，合成完成后清理
- 保留已有代码模式：`ROOT = Path(__file__).parent.parent`、`load_config()`、`console.print()`
- 字体文件需在 shared/fonts/ 下提供，或使用系统字体并给出安装指引

## 架构设计

```mermaid
flowchart TD
    A[run_daily.py 入口] --> B[generate_topics.py]
    B --> C[generate_script.py]
    C --> D[synthesize_audio.py]
    D --> E[compose_video.py]
    E --> F[upload.py]
    F --> G[analytics.py]
    
    D -->|音频 + 时间轴JSON| E
    C -->|脚本 + B-ROLL关键词| E
    E -->|视频MP4 + 缩略图| F
    
    H[config.yaml] -.->|配置驱动| B
    H -.-> D
    H -.-> E
    H -.-> F
    H -.-> G
    
    I[Pexels/Pixabay API] -.->|素材下载| E
    J[ElevenLabs/OpenAI/Azure] -.->|TTS| D
```

## 目录结构

```
d:\code\youtube-channels\
├── pipeline/
│   ├── generate_topics.py        # [已有] AI 批量生成选题
│   ├── generate_script.py        # [已有] AI 生成视频脚本
│   ├── synthesize_audio.py       # [NEW] TTS 配音合成，支持三个提供商切换
│   ├── compose_video.py          # [NEW] 视频合成（素材+字幕+配音+BGM）
│   ├── upload.py                 # [NEW] YouTube Data API v3 自动上传
│   ├── analytics.py              # [NEW] 数据追踪与周报
│   └── run_daily.py              # [NEW] 分步执行日常自动化入口
├── channels/
│   └── science-life/
│       ├── config.yaml           # [NEW] 科學的人生频道配置
│       ├── topics/
│       │   └── topics.yaml       # [NEW] 初始选题数据
│       ├── credentials.json      # [NEW 占位] YouTube OAuth2 凭据占位
│       └── assets/               # [NEW] 频道素材目录（LOGO等占位）
├── shared/
│   ├── stock_footage/            # [NEW] 本地免版权视频素材目录
│   ├── music/                    # [NEW] 背景音乐库目录
│   └── fonts/                    # [NEW] 字体目录
├── docs/
│   ├── strategy.md               # [NEW] 策略手册
│   ├── content-formula.md        # [NEW] 内容公式
│   └── setup-guide.md            # [NEW] 新频道启动指南
├── template/                     # [已有] 频道模板
├── requirements.txt              # [MODIFY] 新增 azure-cognitiveservices-speech, google-api-python-client 等依赖
└── .env.example                  # [已有] API 密钥模板
```

### 文件详细说明

**pipeline/synthesize_audio.py** [NEW]

- 解析脚本中的段落标记（[HOOK]/[SEGMENT]/[CTA]），将脚本拆分为独立段落
- 根据 config.tts.provider 路由到 ElevenLabs/OpenAI/Azure 客户端
- 每段调用 TTS 生成音频，用 pydub 拼接为完整配音
- 生成时间轴 JSON（每段起止时间戳），保存到 channels/{channel}/audio/
- CLI: `python pipeline/synthesize_audio.py --channel science-life --topic-id 001`

**pipeline/compose_video.py** [NEW]

- 读取脚本、音频文件、时间轴 JSON
- 从脚本 [B-ROLL 建议] 提取关键词，搜索 Pexels/Pixabay 素材下载
- 使用 moviepy 构建 CompositeVideoClip：背景素材循环 + 音频 + 字幕层 + BGM
- 字幕样式从 config.video.subtitles 读取，按时间轴分段渲染
- 输出 MP4 到 channels/{channel}/videos/，并生成缩略图
- CLI: `python pipeline/compose_video.py --channel science-life --topic-id 001`

**pipeline/upload.py** [NEW]

- Google OAuth2 授权流程（credentials.json → token.json 自动刷新）
- 调用 YouTube Data API v3 videos.insert 上传视频
- 从脚本文件解析标题/描述/标签，设置 SEO 优化元数据
- 支持排期发布（config.content.upload_time + upload_frequency）
- 上传后更新选题状态为 published，记录 video_id
- CLI: `python pipeline/upload.py --channel science-life --topic-id 001`

**pipeline/analytics.py** [NEW]

- 调用 YouTube Data API v3 获取频道视频列表和统计数据
- 每日数据追加到 channels/{channel}/analytics/daily_report.yaml
- 爆款检测：播放量超阈值时输出 rich 警告
- 周报生成：汇总本周数据，输出到 channels/{channel}/analytics/weekly/
- CLI: `python pipeline/analytics.py --channel science-life --report daily`

**pipeline/run_daily.py** [NEW]

- 分步执行：选题检查 → 脚本生成 → 配音合成 → 视频合成 → 上传 → 数据追踪
- 每步前用 rich.prompt.Confirm 等待用户确认
- 支持 --step 参数从指定步骤开始（断点续跑）
- 支持 --channel 参数指定频道
- 每步完成后输出摘要，便于决策
- CLI: `python pipeline/run_daily.py --channel science-life`

**channels/science-life/config.yaml** [NEW]

- 基于 template/config.yaml，填入科學的人生频道实际信息
- TTS 默认 elevenlabs，video_format 为 landscape，目标5分钟

**channels/science-life/topics/topics.yaml** [NEW]

- 基于 template/topics/topics.yaml，包含初始选题数据

**docs/strategy.md** [NEW]

- 频道矩阵策略、选题策略、发布节奏、SEO 策略

**docs/content-formula.md** [NEW]

- 视频结构公式、标题公式、钩子公式、CTA 公式

**docs/setup-guide.md** [NEW]

- 从零启动新频道的完整步骤指南

**requirements.txt** [MODIFY]

- 新增：azure-cognitiveservices-speech>=1.30.0, google-api-python-client 已有, moviepy 已有

## Agent Extensions

### Skill

- **多模态内容生成**
- Purpose: 在 compose_video.py 中如果 Pexels/Pixabay 无合适素材时，可使用 AI 生成图片作为视频背景素材的备选方案
- Expected outcome: 当外部素材不足时，AI 生成的图片可作为视频背景补充