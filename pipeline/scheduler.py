from __future__ import annotations

"""
定时调度器（v1.0 阶段4 / P1-1）
=================================
真正实现日常无人值守：按频道 config 的 upload_time 每天自动跑流水线。

特性：
  - 从 channels/{ch}/config.yaml 读取 content.upload_time / timezone
  - 到点调用 run_daily(--yes 全自动)
  - 单实例锁：防止多个调度器实例重复触发
  - 失败不崩溃：记录日志，等待下一次触发
  - --once 模式：立即跑一次（测试/CI）

用法：
  python pipeline/scheduler.py --channel science-life --daemon    # 常驻，每天定时
  python pipeline/scheduler.py --channel science-life --once      # 立即跑一次
  python pipeline/scheduler.py --channel science-life --time 09:00 --daemon  # 覆盖时间
"""

import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

if sys.platform == "win32":
    import io
    if sys.stdout.encoding != 'utf-8':
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent
PYTHON = sys.executable  # 当前 venv 的 python
LOG_DIR = ROOT / "logs"


def load_channel_config(channel: str) -> dict:
    cfg = ROOT / "channels" / channel / "config.yaml"
    if not cfg.exists():
        cfg = ROOT / "template" / "config.yaml"
    return yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}


def get_schedule(channel: str, override_time: str = None) -> tuple[str, str]:
    config = load_channel_config(channel)
    content = config.get("content", {})
    upload_time = override_time or content.get("upload_time", "08:00")
    timezone = content.get("timezone", "Asia/Taipei")
    return upload_time, timezone


def run_pipeline_once(channel: str, skip_quality: bool = False) -> bool:
    """执行一次完整流水线（全自动模式）"""
    LOG_DIR.mkdir(exist_ok=True)
    log_file = LOG_DIR / f"schedule_{channel}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    cmd = [PYTHON, str(ROOT / "pipeline" / "run_daily.py"),
           "--channel", channel, "--yes"]
    if skip_quality:
        cmd.append("--skip-quality")

    console.print(f"[cyan]▶ 触发流水线: {' '.join(cmd)}[/cyan]")
    console.print(f"[dim]日志: {log_file}[/dim]")
    try:
        with open(log_file, "w", encoding="utf-8") as f:
            result = subprocess.run(cmd, cwd=str(ROOT), stdout=f, stderr=subprocess.STDOUT, timeout=7200)
        ok = result.returncode == 0
        console.print(f"[{'green' if ok else 'red'}]{'✓' if ok else '✗'} 流水线{'完成' if ok else '失败'} (exit={result.returncode})[/]")
        return ok
    except subprocess.TimeoutExpired:
        console.print("[red]✗ 流水线超时（>2h）[/red]")
        return False
    except Exception as e:
        console.print(f"[red]✗ 流水线异常: {e}[/red]")
        return False


def _acquire_singleton_lock(channel: str) -> bool:
    """单实例锁：防止多个调度器同时运行（用 PID 文件）"""
    lock_file = ROOT / ".scheduler" / f"{channel}.pid"
    lock_file.parent.mkdir(exist_ok=True)
    if lock_file.exists():
        try:
            pid = int(lock_file.read_text().strip())
            import os
            os.kill(pid, 0)  # 检查进程是否存活
            console.print(f"[red]调度器已在运行 (PID {pid})，退出[/red]")
            return False
        except (ValueError, OSError, ProcessLookupError):
            pass  # 陈旧锁，覆盖
    lock_file.write_text(str(__import__("os").getpid()))
    return True


def _release_singleton_lock(channel: str):
    lock_file = ROOT / ".scheduler" / f"{channel}.pid"
    if lock_file.exists():
        lock_file.unlink()


def daemon(channel: str, upload_time: str, timezone: str, skip_quality: bool = False):
    """常驻调度：每天 upload_time 触发一次"""
    try:
        import schedule
    except ImportError:
        console.print("[red]缺少 schedule 库，请运行 bootstrap.bat[/red]")
        return

    if not _acquire_singleton_lock(channel):
        return

    console.print("[bold cyan]YouTube 频道定时调度器[/bold cyan]")
    console.print(f"  频道: {channel}")
    console.print(f"  每日执行时间: {upload_time} ({timezone})")
    console.print(f"  当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    console.print("[dim]按 Ctrl+C 停止[/dim]\n")

    def job():
        console.print(f"\n[bold]⏰ {datetime.now().strftime('%H:%M:%S')} 触发定时任务[/bold]")
        try:
            run_pipeline_once(channel, skip_quality)
        except Exception as e:
            console.print(f"[red]定时任务异常: {e}[/red]")  # 不崩溃，等下次

    schedule.every().day.at(upload_time).do(job)

    try:
        while True:
            schedule.run_pending()
            time.sleep(30)  # 每 30 秒检查一次
    except KeyboardInterrupt:
        console.print("\n[yellow]调度器已停止[/yellow]")
    finally:
        _release_singleton_lock(channel)


def main():
    parser = argparse.ArgumentParser(description="YouTube 频道定时调度器")
    parser.add_argument("--channel", "-c", required=True)
    parser.add_argument("--once", action="store_true", help="立即执行一次后退出")
    parser.add_argument("--daemon", action="store_true", help="常驻后台，每天定时执行")
    parser.add_argument("--time", help="覆盖配置中的发布时间（HH:MM）")
    parser.add_argument("--skip-quality", action="store_true", help="跳过质量门禁")
    args = parser.parse_args()

    upload_time, timezone = get_schedule(args.channel, args.time)

    if args.once:
        ok = run_pipeline_once(args.channel, args.skip_quality)
        sys.exit(0 if ok else 1)
    else:
        daemon(args.channel, upload_time, timezone, args.skip_quality)


if __name__ == "__main__":
    main()
