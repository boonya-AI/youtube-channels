from __future__ import annotations

"""
排期发布执行器（Publish Executor）
==================================
消费 publish_schedule 中到期的排期，调用 upload.run_upload 完成发布并回写状态。

安全约束（多重保险）：
  1. 默认不常驻：只有显式 --daemon 才循环；--once 跑一轮即退出
  2. 平台级总开关 ALLOW_REAL_PUBLISH=false 时，绝不真实上传，只打印「将执行」
  3. upload.run_upload 内部再次调用 assert_publish_allowed() 兜底
  4. --dry-run 只预演
  5. 单实例锁，防止重复触发造成重复视频（upload 本身也有 video_id 幂等）

用法:
  python pipeline/publish_executor.py --once                 # 检查一轮（安全，不常驻）
  python pipeline/publish_executor.py --once --dry-run       # 预演一轮
  python pipeline/publish_executor.py --daemon --interval 60 # 常驻（需总开关开启才真发）
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console

load_dotenv()

if sys.platform == "win32":
    import io
    if getattr(sys.stdout, "encoding", "") != "utf-8":
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from db import get_db                      # noqa: E402
from publish_guard import (                # noqa: E402
    allow_real_publish, token_status, quota_status, assert_publish_allowed,
    PublishBlocked,
)

console = Console(force_terminal=True)
LOCK_DIR = ROOT / ".scheduler"
LOG_DIR = ROOT / "logs"


def _log(msg: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='seconds')}] {msg}"
    console.print(line)
    try:
        LOG_DIR.mkdir(exist_ok=True)
        with open(LOG_DIR / "publish_executor.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _acquire_lock() -> bool:
    LOCK_DIR.mkdir(exist_ok=True)
    lock = LOCK_DIR / "publish_executor.pid"
    if lock.exists():
        try:
            pid = int(lock.read_text(encoding="utf-8").strip())
            # Windows 下用 tasklist 粗判进程是否存在
            import subprocess
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                                 capture_output=True, text=True).stdout
            if str(pid) in out:
                return False
        except Exception:
            pass
    import os
    lock.write_text(str(os.getpid()), encoding="utf-8")
    return True


def _release_lock() -> None:
    try:
        (LOCK_DIR / "publish_executor.pid").unlink(missing_ok=True)
    except Exception:
        pass


def _load_config(channel: str) -> dict:
    import yaml
    cfg = ROOT / "channels" / channel / "config.yaml"
    if not cfg.exists():
        cfg = ROOT / "template" / "config.yaml"
    return yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}


def run_once(dry_run: bool = False, channel_filter: str = "") -> dict:
    """检查并执行一轮到期排期，返回统计。"""
    from upload import run_upload

    db = get_db()
    guard_open = allow_real_publish()
    real = guard_open and not dry_run
    due = db.get_due_schedules()
    if channel_filter:
        due = [r for r in due if r["channel"] == channel_filter]

    # token 续期提醒（未验证应用测试模式约 7 天）
    channels = sorted({r["channel"] for r in due}) or ([channel_filter] if channel_filter else [])
    for ch in channels:
        tok = token_status(ch)
        if tok.get("warning"):
            _log(f"TOKEN 提醒 [{ch}]: {tok['warning']}")

    q = quota_status()
    _log(f"闸门={'开启' if guard_open else '关闭'} | 模式={'真实发布' if real else '预演/拦截'}"
         f" | 到期排期={len(due)} | 今日配额 {q['used_today']}/{q['daily_limit']}"
         f"（剩余可上传 {q['estimated_uploads_left']} 次）")

    if not due:
        return {"checked": 0, "published": 0, "skipped": 0, "failed": 0, "real": real}

    stats = {"checked": len(due), "published": 0, "skipped": 0, "failed": 0, "real": real}
    for row in due:
        sid, ch, tid = row["id"], row["channel"], row["topic_id"]
        label = f"#{sid} {ch}/{tid} @ {row['scheduled_at']}"
        if not real:
            _log(f"跳过（不真实发布）{label}"
                 f" — {'dry-run' if dry_run else 'ALLOW_REAL_PUBLISH=false'}")
            stats["skipped"] += 1
            continue
        if q["remaining"] < 1600:
            _log(f"配额不足，跳过 {label}")
            stats["skipped"] += 1
            continue
        try:
            assert_publish_allowed(dry_run=False)
            _log(f"开始发布 {label}")
            vid = run_upload(ch, tid, _load_config(ch),
                             scheduled_at=row["scheduled_at"], schedule_id=sid)
            if vid:
                db.update_schedule(sid, status="published", video_id=vid,
                                   published_at=datetime.now().isoformat())
                stats["published"] += 1
                _log(f"发布完成 {label} → {vid}")
            else:
                stats["skipped"] += 1
                _log(f"未完成（幂等跳过或空结果）{label}")
        except PublishBlocked as e:
            stats["skipped"] += 1
            _log(f"闸门拦截 {label}: {e}")
        except Exception as e:
            stats["failed"] += 1
            try:
                db.update_schedule(sid, status="failed", error=str(e)[:500])
            except Exception:
                pass
            _log(f"发布失败 {label}: {type(e).__name__}: {e}")
    return stats


def main():
    p = argparse.ArgumentParser(description="排期发布执行器")
    p.add_argument("--channel", default="", help="只处理指定频道")
    p.add_argument("--once", action="store_true", help="跑一轮即退出（默认）")
    p.add_argument("--daemon", action="store_true", help="常驻循环")
    p.add_argument("--interval", type=int, default=60, help="daemon 轮询间隔秒（默认 60）")
    p.add_argument("--dry-run", action="store_true", help="只预演，绝不真实上传")
    args = p.parse_args()

    if args.daemon and not _acquire_lock():
        console.print("[red]已有执行器实例在运行，退出[/red]")
        return
    try:
        if args.daemon:
            _log(f"执行器常驻启动（interval={args.interval}s, dry_run={args.dry_run}）")
            while True:
                run_once(dry_run=args.dry_run, channel_filter=args.channel)
                time.sleep(max(10, args.interval))
        else:
            run_once(dry_run=args.dry_run, channel_filter=args.channel)
    except KeyboardInterrupt:
        _log("执行器被手动停止")
    finally:
        if args.daemon:
            _release_lock()


if __name__ == "__main__":
    main()
