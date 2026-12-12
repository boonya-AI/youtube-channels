from __future__ import annotations

"""
能力建设期沙盒演练器
====================

对指定频道的一批选题跑完整链路，但绝不真实发布：
  Step 1 选题选取（从 DB 读取，不生成新选题）
  Step 2 脚本
  Step 3 分镜图片
  Step 4 TTS 配音
  Step 5 视频合成
  Step 6 上传：只调用 run_upload(dry_run=True)，不调用 YouTube API
  Step 7 数据：能力建设期无真实发布数据，只做模拟记录

用法：
  python pipeline/lab_runner.py --channel lab --simulate --limit 30
  python pipeline/lab_runner.py --channel science-life --limit 5 --skip-upload
  python pipeline/lab_runner.py --channel lab --topic-id 004 --skip-upload

输出：
  reports/lab_run_<timestamp>.json / .md
"""

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yaml
from rich.console import Console

ROOT = Path(__file__).parent.parent
PIPELINE_DIR = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

if sys.platform == "win32":
    import io
    if sys.stdout.encoding != "utf-8":
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

console = Console()

STEP_SEQUENCE = ("topics", "script", "images", "audio", "video", "upload", "analytics")
STEP_LABELS = {
    "topics": "选题选取",
    "script": "生成脚本",
    "images": "分镜图片",
    "audio": "TTS 配音",
    "video": "视频合成",
    "upload": "上传预演",
    "analytics": "数据回流",
}


def load_config(channel: str) -> dict:
    path = ROOT / "channels" / channel / "config.yaml"
    if not path.exists():
        path = ROOT / "template" / "config.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def pick_topic_ids(channel: str, limit: int, topic_id: Optional[str]) -> list[str]:
    from db import get_db
    db = get_db()
    if topic_id:
        return [topic_id.zfill(3)]
    topics = [t for t in db.list_topics(channel, "pending") if t.get("id")]
    topics.sort(key=lambda t: int(t.get("estimated_virality") or 0), reverse=True)
    return [t["id"] for t in topics[:limit]]


def _record(records: list[dict], topic_id: str, step: str, ok: bool,
            detail: str = "", seconds: float = 0.0, skipped: bool = False) -> None:
    records.append({
        "topic_id": topic_id,
        "step": step,
        "label": STEP_LABELS.get(step, step),
        "ok": bool(ok),
        "skipped": bool(skipped),
        "detail": detail,
        "seconds": round(seconds, 2),
    })


def _run_tracked(channel: str, step: str, topic_id: str, func: Callable, *args) -> tuple[bool, str]:
    from run_daily import run_step_tracked
    started = time.time()
    ok, result = run_step_tracked(channel, step, topic_id, func, *args, auto_yes=True)
    detail = "" if ok else (str(result) if result else f"{step} 返回失败")
    return ok, detail or ("完成" if ok else "失败"), time.time() - started


def _simulate_step(records: list[dict], topic_id: str, step: str) -> None:
    _record(records, topic_id, step, True, "模拟模式：未调用真实服务", 0.0, skipped=True)


def _lab_upload(channel: str, topic_id: str, config: dict, skip_upload: bool) -> tuple[bool, str, float]:
    if skip_upload:
        return True, "已跳过：能力建设期不真实发布", 0.0
    started = time.time()
    try:
        from upload import run_upload
        run_upload(channel, topic_id, config, schedule=False, dry_run=True)
        return True, "dry-run 预演完成，未调用 YouTube API", time.time() - started
    except Exception as e:
        return False, f"上传预演失败: {e}", time.time() - started


def _lab_analytics(channel: str, config: dict) -> tuple[bool, str, float]:
    from db import get_db
    db = get_db()
    stats = db.get_topic_stats(channel) if hasattr(db, "get_topic_stats") else {}
    total = stats.get("total", 0)
    return True, f"模拟记录：无真实发布数据，内容库共 {total} 条", 0.0


def run_topic(channel: str, topic_id: str, config: dict, simulate: bool,
              skip_upload: bool) -> list[dict]:
    records: list[dict] = []
    console.print(f"\n[bold cyan]开始演练 {topic_id}[/bold cyan]")

    if simulate:
        for step in STEP_SEQUENCE:
            _simulate_step(records, topic_id, step)
        return records

    import run_daily

    # Step 1：选题已从 DB 选取，记录为完成，不调用 LLM 生成
    _record(records, topic_id, "topics", True, "从待处理选题池选取", 0.0)

    step_funcs = [
        ("script", lambda: run_daily.step_script(channel, config, topic_id, True)),
        ("images", lambda: run_daily.step_images(channel, config, topic_id)),
        ("audio", lambda: run_daily.step_audio(channel, config, topic_id)),
        ("video", lambda: run_daily.step_video(channel, config, topic_id)),
    ]
    for step, func in step_funcs:
        ok, result, seconds = _run_tracked(channel, step, topic_id, func)
        _record(records, topic_id, step, ok, result, seconds)
        if not ok:
            console.print(f"[red]{topic_id} 在 {step} 失败，停止后续步骤[/red]")
            return records

    ok, detail, seconds = _lab_upload(channel, topic_id, config, skip_upload)
    _record(records, topic_id, "upload", ok, detail, seconds, skipped=skip_upload)

    ok, detail, seconds = _lab_analytics(channel, config)
    _record(records, topic_id, "analytics", ok, detail, seconds, skipped=True)
    return records


def write_reports(channel: str, records: list[dict], output_dir: Path,
                  simulate: bool, skip_upload: bool) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = output_dir / f"lab_run_{stamp}.json"
    md_path = output_dir / f"lab_run_{stamp}.md"

    steps_total = len(STEP_SEQUENCE)
    topic_ids = list(dict.fromkeys(r["topic_id"] for r in records))
    success_topics = sum(
        1 for tid in topic_ids
        if all(r["ok"] for r in records if r["topic_id"] == tid) and
        sum(1 for r in records if r["topic_id"] == tid) == steps_total
    )
    failed_steps = Counter(r["step"] for r in records if not r["ok"])
    avg_seconds = round(sum(r["seconds"] for r in records) / max(len(records), 1), 2)

    payload = {
        "channel": channel,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "simulate" if simulate else ("skip-upload" if skip_upload else "dry-run"),
        "topics": len(topic_ids),
        "steps_per_topic": steps_total,
        "success_topics": success_topics,
        "success_rate": round(success_topics / max(len(topic_ids), 1), 4),
        "failed_steps": dict(failed_steps),
        "avg_step_seconds": avg_seconds,
        "real_upload": False,
        "records": records,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# 沙盒演练报告 - {channel}",
        "",
        f"- 生成时间：{payload['generated_at']}",
        f"- 模式：{payload['mode']}",
        f"- 选题数：{len(topic_ids)}，完整成功：{success_topics}，成功率：{payload['success_rate']:.0%}",
        f"- 失败步分布：{dict(failed_steps) or '无'}",
        f"- 真实上传：否",
        "",
        "| 选题 | 步骤 | 结果 | 说明 | 耗时(s) |",
        "|---|---|---|---|---:|",
    ]
    for r in records:
        mark = "跳过" if r["skipped"] else ("通过" if r["ok"] else "失败")
        detail = r["detail"].replace("|", "/").replace("\n", " ")[:80]
        lines.append(f"| {r['topic_id']} | {r['label']} | {mark} | {detail} | {r['seconds']} |")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="能力建设期沙盒演练器（不真实发布）")
    parser.add_argument("--channel", "-c", default="lab", help="频道目录名，默认 lab")
    parser.add_argument("--topic-id", "-t", help="只演练指定选题")
    parser.add_argument("--limit", type=int, default=5, help="从 pending 池取前 N 条，默认 5")
    parser.add_argument("--simulate", action="store_true", help="只模拟步骤，不调用任何真实服务")
    parser.add_argument("--skip-upload", action="store_true", help="跳过上传预演（仍不真实发布）")
    parser.add_argument("--output-dir", default=str(ROOT / "reports"), help="报表输出目录")
    args = parser.parse_args()

    config = load_config(args.channel)
    topic_ids = pick_topic_ids(args.channel, args.limit, args.topic_id)
    if not topic_ids:
        console.print(f"[yellow]{args.channel} 没有可演练的 pending 选题[/yellow]")
        return 1

    console.print(f"[bold cyan]沙盒演练：{args.channel}，{len(topic_ids)} 条选题[/bold cyan]")
    if args.simulate:
        console.print("[yellow]模拟模式：不会调用脚本、图片、TTS、合成或上传服务[/yellow]")
    elif not args.skip_upload:
        console.print("[yellow]上传步骤只做 dry-run 预演，绝不调用 YouTube API[/yellow]")

    records: list[dict] = []
    for topic_id in topic_ids:
        records.extend(run_topic(args.channel, topic_id, config, args.simulate, args.skip_upload))

    json_path, md_path = write_reports(
        args.channel, records, Path(args.output_dir), args.simulate, args.skip_upload
    )
    console.print(f"\n[green]演练完成[/green]")
    console.print(f"  JSON: {json_path}")
    console.print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
