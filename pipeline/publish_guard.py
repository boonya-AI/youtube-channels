from __future__ import annotations

"""
发布闸门（Publishing Guard）
============================
集中式把守所有「真实调用 YouTube 上传 API」的入口，避免误发布。

三道约束：
  1. 平台级总开关 ALLOW_REAL_PUBLISH（.env，默认 false）
  2. dry-run 模式：只做预检与演练，绝不调用 API
  3. 上传前预检 preflight()：产出目标频道、隐私状态、配额、风险清单

配额口径（YouTube Data API v3 默认 10000 units/天）：
  videos.insert   ≈ 1600 units
  thumbnails.set  ≈   50 units

用法:
    from publish_guard import assert_publish_allowed, preflight, get_guard_status
    assert_publish_allowed(dry_run=False)
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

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
ENV_FILE = ROOT / ".env"

ENV_SWITCH = "ALLOW_REAL_PUBLISH"
QUOTA_DAILY_LIMIT = 10000
QUOTA_COST_UPLOAD = 1600
QUOTA_COST_THUMBNAIL = 50
# 未验证应用（测试模式）下 refresh token 约 7 天失效
TEST_MODE_REFRESH_DAYS = 7
TOKEN_REAUTH_WARN_DAYS = 2


class PublishBlocked(RuntimeError):
    """真实发布被闸门拦截。"""
    pass


# ─────────────────────────── 平台级总开关 ───────────────────────────

def _read_env_value(key: str) -> str:
    """直接读 .env，避免依赖进程内可能过期的环境变量。"""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                if k.strip() == key:
                    return v.strip()
    return ""


def allow_real_publish() -> bool:
    """平台级总开关：只有显式为 true/1/yes 才放行。"""
    val = (_read_env_value(ENV_SWITCH) or os.environ.get(ENV_SWITCH, "")).strip().lower()
    return val in ("true", "1", "yes", "on")


def set_allow_real_publish(value: bool) -> bool:
    """写回 .env（保留其他键与注释），并同步当前进程环境变量。"""
    val = "true" if value else "false"
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines(keepends=True) if ENV_FILE.exists() else []
    out, updated = [], False
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            if k.strip() == ENV_SWITCH:
                out.append(f"{ENV_SWITCH}={val}\n")
                updated = True
                continue
        out.append(line)
    if not updated:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(f"{ENV_SWITCH}={val}\n")
    ENV_FILE.write_text("".join(out), encoding="utf-8")
    os.environ[ENV_SWITCH] = val
    return value


def assert_publish_allowed(dry_run: bool = False) -> None:
    """所有真实上传入口必须先调用；dry-run 永远放行（因为不调 API）。"""
    if dry_run:
        return
    if not allow_real_publish():
        raise PublishBlocked(
            "真实发布已被平台级闸门拦截：ALLOW_REAL_PUBLISH=false。"
            "当前为能力建设期，请用 dry-run 预演，或在确认真实频道定位后显式开启开关。"
        )


# ─────────────────────────── token 状态 ───────────────────────────

def token_status(channel: str) -> dict:
    """返回 token 有效性与测试模式续期风险（不发起网络请求）。"""
    from google.oauth2.credentials import Credentials

    token_file = ROOT / "channels" / channel / "token.json"
    result = {
        "channel": channel, "exists": token_file.exists(),
        "valid": False, "expired": False, "has_refresh_token": False,
        "expiry": "", "refresh_age_days": None,
        "needs_reauth": False, "warning": "",
    }
    if not token_file.exists():
        result["warning"] = "未找到 token.json，需先完成 OAuth 授权"
        return result
    try:
        c = Credentials.from_authorized_user_file(str(token_file))
        result["valid"] = bool(c.valid)
        result["expired"] = bool(c.expired)
        result["has_refresh_token"] = bool(c.refresh_token)
        result["expiry"] = c.expiry.isoformat() if c.expiry else ""
        # 测试模式下 refresh token 自授权起约 7 天失效；用文件修改时间保守估算
        age_days = (datetime.now() - datetime.fromtimestamp(token_file.stat().st_mtime)).days
        result["refresh_age_days"] = age_days
        if age_days >= TEST_MODE_REFRESH_DAYS:
            result["needs_reauth"] = True
            result["warning"] = "未验证应用（测试模式）refresh token 约 7 天失效，建议重新授权"
        elif age_days >= TEST_MODE_REFRESH_DAYS - TOKEN_REAUTH_WARN_DAYS:
            result["warning"] = f"距离测试模式 refresh token 失效约 {TEST_MODE_REFRESH_DAYS - age_days} 天，请准备重新授权"
    except Exception as e:
        result["warning"] = f"token 读取失败：{e}"
        result["needs_reauth"] = True
    return result


# ─────────────────────────── 配额 ───────────────────────────

def quota_status() -> dict:
    from db import get_db
    used = get_db().quota_used_today()
    return {
        "daily_limit": QUOTA_DAILY_LIMIT,
        "used_today": used,
        "remaining": max(0, QUOTA_DAILY_LIMIT - used),
        "cost_per_upload": QUOTA_COST_UPLOAD,
        "cost_per_thumbnail": QUOTA_COST_THUMBNAIL,
        "estimated_uploads_left": max(0, (QUOTA_DAILY_LIMIT - used) // QUOTA_COST_UPLOAD),
        "note": "YouTube 配额按美西时间每日重置，此处按本地自然日保守估算",
    }


def record_upload_quota(channel: str, video_id: str, has_thumbnail: bool = False) -> None:
    from db import get_db
    db = get_db()
    db.record_quota(channel, "videos.insert", QUOTA_COST_UPLOAD, video_id)
    if has_thumbnail:
        db.record_quota(channel, "thumbnails.set", QUOTA_COST_THUMBNAIL, video_id)


# ─────────────────────────── 预检 ───────────────────────────

def _target_channel(channel: str) -> dict:
    """上传目标频道由 OAuth token 决定，config.channel_id 只是记录。"""
    cred_file = ROOT / "channels" / channel / "token.json"
    cfg_file = ROOT / "channels" / channel / "config.yaml"
    configured_name, configured_id = "", ""
    if cfg_file.exists():
        try:
            import yaml
            cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
            ch = cfg.get("channel", {})
            configured_name = ch.get("name", "")
            configured_id = ch.get("channel_id", "")
        except Exception:
            pass
    return {
        "config_channel_name": configured_name,
        "config_channel_id": configured_id,
        "token_file": str(cred_file),
        "decided_by": "OAuth token（非 config.channel_id）",
        "id_match": bool(configured_id),
    }


def preflight(channel: str, topic_id: str, scheduled_at: str = "",
              schedule: bool = False) -> dict:
    """上传前预检：只读取本地状态，绝不调用 YouTube API。"""
    from db import get_db
    db = get_db()
    tid = str(topic_id).zfill(3)
    topic = db.get_topic(channel, tid)
    checks, warnings = [], []

    def check(name: str, ok: bool, detail: str = ""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            warnings.append(f"{name}：{detail or '未通过'}")

    check("选题存在", topic is not None, f"{channel}/{tid}")
    video_path = ROOT / "channels" / channel / "videos" / f"{tid}.mp4"
    check("成片存在", video_path.exists(), str(video_path))
    script_dir = ROOT / "channels" / channel / "scripts"
    scripts = list(script_dir.glob(f"{tid}*")) if script_dir.exists() else []
    check("脚本存在", bool(scripts), f"{len(scripts)} 个匹配文件")
    thumb_dir = ROOT / "channels" / channel / "thumbnails"
    thumb = list(thumb_dir.glob(f"{tid}*")) if thumb_dir.exists() else []
    check("封面存在", bool(thumb), f"{len(thumb)} 个匹配文件（缺失不影响主流程）")
    tok = token_status(channel)
    check("授权有效", tok["valid"], tok["warning"] or "token.json 可用")
    q = quota_status()
    check("配额充足", q["remaining"] >= QUOTA_COST_UPLOAD,
          f"今日剩余 {q['remaining']} units，单次上传需 {QUOTA_COST_UPLOAD}")

    if topic and (topic.get("video_id") or "").strip():
        warnings.append("该选题已有 video_id，run_upload 会幂等跳过（如需重传须 --force）")

    target = _target_channel(channel)
    if target["config_channel_name"]:
        warnings.append(
            f"注意：config 写的是「{target['config_channel_name']}」，但实际上传目标由 OAuth token 决定，"
            f"请确认 token 对应频道与内容定位一致"
        )

    guard_on = allow_real_publish()
    return {
        "channel": channel,
        "topic_id": tid,
        "topic": (topic or {}).get("topic", ""),
        "topic_status": (topic or {}).get("status", ""),
        "scheduled_at": scheduled_at,
        "schedule": bool(schedule or scheduled_at),
        "would_privacy": "private（+ publishAt 排期公开）" if (schedule or scheduled_at) else "public（立即公开）",
        "would_cost_units": QUOTA_COST_UPLOAD + (QUOTA_COST_THUMBNAIL if thumb else 0),
        "target": target,
        "token": tok,
        "quota": q,
        "checks": checks,
        "warnings": warnings,
        "all_checks_passed": all(c["ok"] for c in checks),
        "guard_open": guard_on,
        "allowed": guard_on,
        "blocked_reason": "" if guard_on else "平台级闸门 ALLOW_REAL_PUBLISH=false；仅允许 dry-run 预演",
        "notice": "预检不调用任何 YouTube API",
    }


def get_guard_status(channel: str = "") -> dict:
    """发布闸门总览（供 Web 展示）。"""
    from db import get_db
    db = get_db()
    due = db.get_due_schedules()
    tok = token_status(channel) if channel else None
    return {
        "allow_real_publish": allow_real_publish(),
        "env_switch": ENV_SWITCH,
        "mode": "真实发布已开启" if allow_real_publish() else "能力建设期（禁止真实发布）",
        "quota": quota_status(),
        "due_schedules": len(due),
        "due_items": [{"id": r["id"], "channel": r["channel"],
                       "topic_id": r["topic_id"], "scheduled_at": r["scheduled_at"]}
                      for r in due[:10]],
        "token": tok,
        "reauth_warning": (tok or {}).get("warning", ""),
        "refreshed_at": datetime.now().isoformat(timespec="seconds"),
    }
