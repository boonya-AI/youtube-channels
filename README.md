# YouTube 频道自动化流水线（v1.0）

> **v1.0 目标**：单频道从 0 到 1 真正跑通——选题 → 脚本 → 图片 → 配音 → 视频 → 上传 → 数据，闭环可运转。
> 不追求多频道规模化（见 `plan/2026-12-11-优化实施计划.md`）。

## 环境要求

- **Python 3.10**（项目根目录 `.python-version` 已锁定；用 pyenv 时会自动切换）
- 无需系统安装 FFmpeg（由 `imageio-ffmpeg` 内置提供）

## 快速开始（全新环境一条命令）

```bat
:: 1. 一键初始化：建虚拟环境 + 装依赖 + 环境自检
bootstrap.bat

:: 2. 配置 API Key
copy .env.example .env
:: 编辑 .env，至少填入 LLM_PROVIDER 对应的 Key（默认 DeepSeek）

:: 3. 启动 Web 界面
start_web.bat
:: 浏览器打开 http://localhost:7860
```

## 命令行运行流水线

```bat
:: 全自动跑当天（从选题开始，全部自动确认）
.venv\Scripts\python.exe pipeline\run_daily.py --channel science-life --yes

:: 从第 2 步（脚本）断点续跑
.venv\Scripts\python.exe pipeline\run_daily.py --channel science-life --yes --step 2

:: 指定选题 ID
.venv\Scripts\python.exe pipeline\run_daily.py --channel science-life --topic-id <ID>

:: 环境自检
.venv\Scripts\python.exe scripts\check_env.py
```

## 目录结构

```
youtube-channels/
├── .python-version      # Python 版本锁定（3.10.0）
├── bootstrap.bat        # 一键环境初始化
├── start_web.bat        # Web 启动（统一走 .venv）
├── requirements.txt     # 依赖清单
├── .env.example         # API 密钥模板
├── scripts/
│   └── check_env.py     # 环境自检
├── plan/                # 实施计划（按日期归档）
├── template/            # 新频道模板
├── channels/            # 频道实例
│   └── science-life/    # v1.0 目标频道
├── pipeline/            # 自动化生产流水线
├── shared/              # 公共资源（字体/音乐/素材）
├── web/                 # FastAPI Web 界面
└── docs/                # 文档
```

## 流水线步骤

`run_daily.py --step N` 对应：

| 步骤 | 说明 |
|---|---|
| 1 | 选题生成（generate_topics.py） |
| 2 | 脚本生成（generate_script.py） |
| 3 | 图片生成（generate_images.py，Pollinations/SiliconFlow） |
| 4 | 配音合成（synthesize_audio.py，Edge-TTS） |
| 5 | 视频合成（compose_video.py，FFmpeg） |
| 6 | 上传（upload.py，YouTube Data API） |
| 7 | 数据追踪（analytics.py） |

## 常见问题

**Q: 提示找不到 Python / uvicorn？**
A: 先跑 `bootstrap.bat` 建好 `.venv`，所有脚本统一走 `.venv\Scripts\python.exe`，不再依赖系统 Python 路径。

**Q: FFmpeg 相关报错？**
A: 项目用 `imageio-ffmpeg` 内置 FFmpeg，无需系统安装。运行 `scripts\check_env.py` 检查。

**Q: 如何切换 AI 模型 / TTS？**
A: 在 `.env` 设置 `LLM_PROVIDER`，在频道 `config.yaml` 设置 `tts.provider`，详见 `.env.example` 注释。
