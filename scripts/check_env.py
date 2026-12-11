#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
环境自检脚本（P0-1 验收工具）
用途：检查依赖、配置、FFmpeg、目录结构是否就绪
运行：.venv/Scripts/python.exe scripts/check_env.py
退出码：0=全部通过，1=有缺失项
"""
import sys
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 代码实际 import 的第三方模块 -> pip 包名
REQUIRED_MODULES = [
    ("yaml", "pyyaml"),
    ("dotenv", "python-dotenv"),
    ("requests", "requests"),
    ("rich", "rich"),
    ("tqdm", "tqdm"),
    ("pytz", "pytz"),
    ("anthropic", "anthropic"),
    ("openai", "openai"),
    ("edge_tts", "edge-tts"),
    ("pydub", "pydub"),
    ("moviepy.editor", "moviepy<2"),
    ("PIL", "pillow"),
    ("numpy", "numpy"),
    ("imageio_ffmpeg", "imageio-ffmpeg"),
    ("googleapiclient.discovery", "google-api-python-client"),
    ("google.oauth2.credentials", "google-auth-oauthlib"),
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("sse_starlette", "sse-starlette"),
]

REQUIRED_DIRS = ["pipeline", "web", "shared", "channels/science-life", "template"]


def check_modules():
    print("\n[1/4] 检查 Python 依赖 ...")
    missing = []
    for mod, pkg in REQUIRED_MODULES:
        try:
            __import__(mod)
            print(f"  [OK] {mod}")
        except Exception as e:
            print(f"  [MISSING] {mod}  (pip install {pkg})  -> {type(e).__name__}")
            missing.append((mod, pkg))
    return missing


def check_ffmpeg():
    print("\n[2/4] 检查 FFmpeg ...")
    if shutil.which("ffmpeg"):
        print(f"  [OK] 系统 ffmpeg: {shutil.which('ffmpeg')}")
        return True
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        print(f"  [OK] imageio-ffmpeg 内置: {exe}")
        return True
    except Exception:
        print("  [MISSING] 未找到 ffmpeg（应随 imageio-ffmpeg 安装）")
        return False


def check_dirs():
    print("\n[3/4] 检查目录结构 ...")
    missing = []
    for d in REQUIRED_DIRS:
        p = ROOT / d
        if p.is_dir():
            print(f"  [OK] {d}")
        else:
            print(f"  [MISSING] {d}")
            missing.append(d)
    return missing


def check_config():
    print("\n[4/4] 检查配置 ...")
    issues = []
    env_example = ROOT / ".env.example"
    if env_example.exists():
        print("  [OK] .env.example 存在")
    else:
        print("  [MISSING] .env.example")
        issues.append(".env.example")

    env_file = ROOT / ".env"
    if env_file.exists():
        print("  [OK] .env 已创建")
    else:
        print("  [WARN] .env 未创建（复制 .env.example 并填入 API Key）")

    ch_cfg = ROOT / "channels/science-life/config.yaml"
    if ch_cfg.exists():
        print("  [OK] channels/science-life/config.yaml 存在")
    else:
        print("  [MISSING] channels/science-life/config.yaml")
        issues.append("config.yaml")
    return issues


def main():
    print("=" * 56)
    print("youtube-channels 环境自检")
    print(f"Python: {sys.version.split()[0]}  ({sys.executable})")
    print("=" * 56)

    missing_mod = check_modules()
    ffmpeg_ok = check_ffmpeg()
    missing_dir = check_dirs()
    config_issue = check_config()

    total = len(missing_mod) + (0 if ffmpeg_ok else 1) + len(missing_dir) + len(config_issue)
    print("\n" + "=" * 56)
    if total == 0:
        print("[PASS] 环境自检通过，可以运行项目。")
        return 0
    else:
        print(f"[FAIL] 发现 {total} 个问题，请按上方提示修复。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
