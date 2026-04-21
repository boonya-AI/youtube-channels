# YouTube 多频道矩阵管理项目

## 项目定位

基于 **@科學的人生** 模式的 YouTube 多频道内容矩阵系统。

核心策略：AI 生产流水线 + 日更策略 + 多账号矩阵 = 可规模化的流量增长体系

---

## 流量密码核心逻辑

```
选题库 (AI 生成) 
  ↓
脚本生成 (Claude API)
  ↓
配音合成 (TTS)
  ↓
视频合成 (FFmpeg + 素材库)
  ↓
自动上传 (YouTube Data API)
  ↓
数据追踪 (Analytics)
```

---

## 频道矩阵规划

| 目录 | 频道名 | 定位 | 状态 |
|------|--------|------|------|
| `channels/science-life/` | 科學的人生 | 科学解释日常生活 | 参考标杆 |
| `channels/psychology/` | 心理密碼 | 心理学与行为科学 | 待启动 |
| `channels/health/` | 身體奧秘 | 医学与健康科学 | 待启动 |
| `channels/history/` | 歷史真相 | 冷知识与历史科学 | 待启动 |

---

## 项目结构

```
youtube-channels/
├── template/               # 新频道模板（复制此目录）
│   ├── config.yaml         # 频道配置
│   ├── prompts/            # AI 提示词模板
│   ├── topics/             # 选题数据库
│   └── assets/             # 频道素材（LOGO、片头等）
├── channels/               # 各频道实例
│   └── {channel-name}/     # 从 template 复制
├── pipeline/               # 自动化生产流水线
│   ├── generate_topics.py  # AI 批量生成选题
│   ├── generate_script.py  # AI 生成视频脚本
│   ├── synthesize_audio.py # TTS 音频合成
│   ├── compose_video.py    # 视频合成
│   ├── upload.py           # YouTube 自动上传
│   └── analytics.py        # 数据追踪分析
├── shared/                 # 公共资源
│   ├── stock_footage/      # 免版权视频素材
│   ├── music/              # 背景音乐库
│   └── fonts/              # 字体
└── docs/                   # 文档
    ├── strategy.md         # 策略手册
    ├── content-formula.md  # 内容公式
    └── setup-guide.md      # 新频道启动指南
```

---

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API 密钥
cp .env.example .env
# 编辑 .env 填入 Claude API Key、YouTube API Key 等

# 3. 基于模板创建新频道
cp -r template channels/my-channel
cd channels/my-channel
# 编辑 config.yaml 填入频道信息

# 4. 批量生成本周选题
python pipeline/generate_topics.py --channel my-channel --days 7

# 5. 生成今日视频
python pipeline/run_daily.py --channel my-channel
```

# 启动命令

```bash
python -m uvicorn web.api:app --port 7860
```