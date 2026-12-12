from __future__ import annotations

"""
发布就绪检查器（Release Readiness）
====================================
聚合「频道授权 / 视频质量 / 封面 / 发布闸门 / 配额 / 幂等」多维状态，
给出一键可发的判定。

设计原则：
  - --check 只读本地状态 + token 元数据，绝不调用 YouTube API、绝不发布。
  - --publish 仅当闸门已由用户显式开启（ALLOW_REAL_PUBLISH=true）且二次确认后，
    才转交 upload.run_upload 真实上传；本脚本绝不自作主张打开闸门。
  - dry-run 永远安全：预演不产生任何外部副作用。

用法:
    python pipeline/release.py --check --channel science-life --topic-id 004
    python pipeline/release.py --ready          # 汇总所有频道的就绪内容
    python pipeline/release.py --publish --channel science-life --topic-id 004 \
        --confirm --scheduled-at 2026-12-20T18:00:00   # 需闸门已开 + --confirm
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

if sys.platform == "win32":
    import io
    if getattr(sys.stdout, "encoding", "") != "utf-8":
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))


def _load_config(channel: str) -> dict:
    p = ROOT / "channels" / channel / "config.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def check_topic(channel: str, topic_id: str) -> dict:
    """单条内容的发布就绪度检查（只读，不调 API）。"""
    from publish_guard import preflight, allow_real_publish
    from upload import get_thumbnail_path
    from db import get_db

    tid = str(topic_id).zfill(3)
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    # 1. 授权（token 元数据；过期但有 refresh token 视为可续期）
    from publish_guard import token_status
    tok = token_status(channel)
    auth_ok = tok["valid"] or (tok.get("has_refresh_token") and not tok.get("needs_reauth"))
    add("频道授权", bool(auth_ok), tok.get("warning") or "token 可用/可自动续期")

    # 2. 质量门禁
    qr_path = ROOT / "channels" / channel / "quality" / f"{tid}_quality_report.json"
    quality = None
    if qr_path.exists():
        try:
            quality = json.loads(qr_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    add("质量门禁通过", bool(quality and quality.get("verdict") == "pass"),
        (quality or {}).get("blocked_reasons", ["无质量报告"])[:3])
    add("人工已审核", bool(quality and quality.get("human_approved")),
        (quality or {}).get("reviewed_at", "未审核"))

    # 3. 封面
    thumb = get_thumbnail_path(channel, tid)
    add("封面可用", thumb is not None, str(thumb) if thumb else "无选中封面")

    # 4. 上传前预检（成片/脚本/配额/幂等）
    pf = preflight(channel, tid)
    for c in pf["checks"]:
        add(f"预检·{c['name']}", c["ok"], c["detail"])

    # 5. 内容状态（不应是 published）
    db = get_db()
    topic = db.get_topic(channel, tid)
    st = (topic or {}).get("status", "")
    add("内容未发布", st != "published" and not (topic or {}).get("video_id"),
        f"status={st}, video_id={(topic or {}).get('video_id', '')}")

    passed = all(c["ok"] for c in checks)
    gate_open = allow_real_publish()
    return {
        "channel": channel,
        "topic_id": tid,
        "title": (topic or {}).get("topic", ""),
        "ready": passed,
        "publishable": passed and gate_open,
        "gate_open": gate_open,
        "checks": checks,
        "failed": [c for c in checks if not c["ok"]],
        "preflight": pf,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def ready_overview() -> dict:
    """汇总所有频道的可发布内容。"""
    from db import get_db
    db = get_db()
    channels = []
    ch_root = ROOT / "channels"
    for d in sorted(ch_root.iterdir()):
        if d.is_dir() and (d / "config.yaml").exists():
            channels.append(d.name)

    overview = []
    for ch in channels:
        qdir = ch_root / ch / "quality"
        if not qdir.exists():
            continue
        for qf in sorted(qdir.glob("*_quality_report.json")):
            tid = qf.name.split("_")[0]
            r = check_topic(ch, tid)
            overview.append({
                "channel": ch, "topic_id": tid, "title": r["title"],
                "ready": r["ready"], "publishable": r["publishable"],
                "gate_open": r["gate_open"],
                "failed": [c["name"] for c in r["failed"]],
            })
    return {"generated_at": datetime.now().isoformat(timespec="seconds"),
            "total": len(overview), "items": overview}


def do_publish(channel: str, topic_id: str, scheduled_at: str, confirm: bool) -> dict:
    """真实发布：仅当闸门已开 + 显式确认；本函数不打开闸门。"""
    from publish_guard import allow_real_publish, assert_publish_allowed
    from upload import run_upload

    check = check_topic(channel, topic_id)
    if not check["ready"]:
        return {"ok": False, "error": "内容未达可发布状态",
                "failed": [c["name"] for c in check["failed"]]}
    if not allow_real_publish():
        return {"ok": False, "error": "平台闸门未开启（ALLOW_REAL_PUBLISH=false），拒绝发布"}
    if not confirm:
        return {"ok": False, "error": "缺少 --confirm 显式确认，拒绝发布"}

    # 真正过闸门（双保险）
    assert_publish_allowed(dry_run=False)
    config = _load_config(channel)
    video_id = run_upload(
        channel, str(topic_id).zfill(3), config,
        schedule=bool(scheduled_at),
        force=False,
        dry_run=False,
        scheduled_time=scheduled_at or None,
    )
    return {"ok": True, "video_id": video_id, "channel": channel,
            "topic_id": str(topic_id).zfill(3)}


def main():
    parser = argparse.ArgumentParser(description="发布就绪检查器")
    parser.add_argument("--check", action="store_true", help="检查单条内容就绪度")
    parser.add_argument("--ready", action="store_true", help="汇总所有频道可发布内容")
    parser.add_argument("--publish", action="store_true", help="真实发布（需闸门已开+--confirm）")
    parser.add_argument("--channel", help="频道目录名")
    parser.add_argument("--topic-id", help="选题 ID")
    parser.add_argument("--scheduled-at", default="", help="排期时间 ISO8601，给定则 private+publishAt")
    parser.add_argument("--confirm", action="store_true", help="显式确认（--publish 必需）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    if args.ready:
        result = ready_overview()
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"发布就绪汇总（{result['generated_at']}）共 {result['total']} 条质量报告：")
            for it in result["items"]:
                flag = "✅可发布" if it["publishable"] else ("⚠️就绪待开闸" if it["ready"] else "❌")
                print(f"  {flag} {it['channel']}/{it['topic_id']} {it['title'][:24]}  "
                      f"gate={'开' if it['gate_open'] else '关'} 缺口={','.join(it['failed']) or '-'}")
        return

    if not args.channel or not args.topic_id:
        parser.error("--check/--publish 需要 --channel 与 --topic-id")

    if args.publish:
        result = do_publish(args.channel, args.topic_id, args.scheduled_at, args.confirm)
    else:
        result = check_topic(args.channel, args.topic_id)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if "ready" in result:
        print(f"\n{'='*54}")
        print(f"发布就绪检查: {result['channel']}/{result['topic_id']}  {result['title'][:30]}")
        print('='*54)
        for c in result["checks"]:
            mark = "✅" if c["ok"] else "❌"
            print(f"  {mark} {c['name']}" + (f" — {c['detail']}" if c["detail"] else ""))
        print('-'*54)
        print(f"  就绪: {'是' if result['ready'] else '否'}  |  "
              f"闸门: {'开' if result['gate_open'] else '关'}  |  "
              f"可发布: {'是' if result['publishable'] else '否'}")
        if result["failed"]:
            print(f"  缺口 {len(result['failed'])} 项：{', '.join(c['name'] for c in result['failed'])}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
