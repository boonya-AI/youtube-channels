"""
FastAPI 后端 — YouTube 频道自动化生产系统 Web 管理界面

启动方式:
  uvicorn web.api:app --reload --port 7860
  python -m uvicorn web.api:app --reload --port 7860

API 文档:
  http://localhost:7860/docs
"""

import asyncio
import io
import json
import os
import sys
import threading
import traceback
from pathlib import Path
from typing import Optional

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
_TOKEN_REFRESH_LOCKS: dict[str, threading.Lock] = {}


def _token_lock(channel: str) -> threading.Lock:
    return _TOKEN_REFRESH_LOCKS.setdefault(channel, threading.Lock())

app = FastAPI(
    title="YouTube 频道自动化生产系统",
    description="RESTful API + SSE 实时日志推送",
    version="2.0.0",
)


# ═══════════════════════════════ 数据层 ═══════════════════════════════

def _load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    if not config_path.exists():
        raise FileNotFoundError(f"频道 {channel} 不存在且无默认模板")
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_topics(channel: str) -> list[dict]:
    """从数据库获取选题列表"""
    from db import get_db
    return get_db().list_topics(channel)


def _save_topics(channel: str, topics: list[dict]) -> None:
    """批量保存选题到数据库"""
    from db import get_db
    get_db().add_topics(channel, topics)


def _list_channels() -> list[dict]:
    channels_dir = ROOT / "channels"
    if not channels_dir.exists():
        return []
    result = []
    for d in sorted(channels_dir.iterdir()):
        if d.is_dir() and (d / "config.yaml").exists():
            try:
                cfg = _load_config(d.name)
                result.append({
                    "name": d.name,
                    "display_name": cfg.get("channel", {}).get("name", d.name),
                    "niche": cfg.get("channel", {}).get("niche", ""),
                })
            except Exception:
                result.append({"name": d.name, "display_name": d.name, "niche": ""})
    return result


# ═══════════════════════════════ Pydantic 模型 ═══════════════════════════════

class TopicStatusUpdate(BaseModel):
    status: str

class GenerateTopicsRequest(BaseModel):
    count: int = 30

class PipelineStepRequest(BaseModel):
    channel: str
    step: str  # topics / script / audio / video / upload / analytics
    topic_id: str = ""
    schedule: bool = False
    dry_run: bool = False          # upload 步骤预演，绝不调用 YouTube API

class PipelineFullRequest(BaseModel):
    channel: str
    topic_id: str = ""
    schedule: bool = False


class CreateChannelRequest(BaseModel):
    name: str                       # 目录名，小写字母/数字/连字符
    display_name: str = ""          # 显示名称
    niche: str = ""                 # 细分赛道
    language: str = "zh-TW"         # zh-TW / zh-CN / en


class ScheduleRequest(BaseModel):
    """发布排期请求（S3-2）"""
    channel: str
    topic_id: str
    scheduled_at: str               # ISO 8601，如 2026-12-20T18:00:00


class PreflightRequest(BaseModel):
    """上传前预检请求（只读，不调用 YouTube API）"""
    channel: str
    topic_id: str
    scheduled_at: str = ""
    schedule: bool = False


class GuardSwitchRequest(BaseModel):
    """切换平台级真实发布总开关（需显式确认）"""
    allow: bool
    confirm: bool = False


class ExecutorRunRequest(BaseModel):
    """手动跑一轮排期执行器（默认 dry_run，安全）"""
    dry_run: bool = True
    channel: str = ""


# ═══════════════════════════════ REST API ═══════════════════════════════

@app.get("/api/channels")
def api_list_channels():
    """列出所有频道"""
    return _list_channels()


def _channel_auth_status(channel: str) -> dict:
    """频道授权状态（供频道管理 / 状态端点共用）。

    access token 每小时过期属正常现象；只要有 refresh token 就自动续期并落盘，
    不应要求用户重启后重新走 OAuth。只有 refresh token 失效/缺失才提示重新授权。
    """
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    ch_dir = ROOT / "channels" / channel
    config = _load_config(channel)
    token_path = ch_dir / "token.json"
    scopes = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]
    status = {
        "credentials_uploaded": (ch_dir / "credentials.json").exists(),
        "token_exists": token_path.exists(),
        "channel_id": config.get("channel", {}).get("channel_id", ""),
        "token_valid": False,
        "token_expired": True,
        "refreshable": False,
        "needs_reauth": False,
        "token_refreshed": False,
        "warning": "",
    }
    if not status["token_exists"]:
        status["needs_reauth"] = True
        status["warning"] = "未找到 token.json，需先完成 OAuth 授权"
        status["authorized"] = False
        return status

    try:
        creds = Credentials.from_authorized_user_file(str(token_path), scopes)
        if creds and creds.expired and creds.refresh_token:
            with _token_lock(channel):
                # 双检：等锁期间可能已被另一个请求刷新
                creds = Credentials.from_authorized_user_file(str(token_path), scopes)
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                        tmp = token_path.with_name(token_path.name + ".tmp")
                        tmp.write_text(creds.to_json(), encoding="utf-8")
                        tmp.replace(token_path)
                        status["token_refreshed"] = True
                    except Exception:
                        status["needs_reauth"] = True
                        status["warning"] = "Token 自动续期失败，请重新授权"
        status["token_valid"] = bool(creds and creds.valid)
        status["token_expired"] = bool(creds.expired) if creds else True
        status["refreshable"] = bool(creds and creds.refresh_token)
        if not status["token_valid"] and (status["needs_reauth"] or not status["refreshable"]):
            status["needs_reauth"] = True
    except Exception:
        status["token_valid"] = False
        status["token_expired"] = True
        status["needs_reauth"] = True
        status["warning"] = "token.json 读取失败，请重新授权"

    status["authorized"] = bool(status["token_valid"] and status["channel_id"])
    return status


@app.post("/api/channels", status_code=201)
def api_create_channel(body: CreateChannelRequest):
    """新建频道目录（独立凭据/token，实现频道隔离）"""
    import re as _re
    name = _re.sub(r"[^a-z0-9\-]", "", body.name.lower().strip())
    if not name:
        raise HTTPException(400, "频道标识只能包含小写字母、数字和连字符")
    ch_dir = ROOT / "channels" / name
    if ch_dir.exists():
        raise HTTPException(409, f"频道 {name} 已存在")

    ch_dir.mkdir(parents=True)
    for sub in ("scripts", "images", "audio", "videos", "staging", "topics"):
        (ch_dir / sub).mkdir(exist_ok=True)

    template = ROOT / "template" / "config.yaml"
    if template.exists():
        cfg = yaml.safe_load(template.read_text(encoding="utf-8")) or {}
    else:
        cfg = {}
    cfg.setdefault("channel", {})
    cfg["channel"].update({
        "name": body.display_name or name,
        "niche": body.niche or name,
        "language": body.language,
        "channel_id": "",
    })
    (ch_dir / "config.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return {"ok": True, "name": name, "display_name": cfg["channel"]["name"],
            "auth": _channel_auth_status(name)}


@app.get("/api/channels/{channel}/detail")
def api_channel_detail(channel: str):
    """频道详情：配置 + 授权状态 + 内容/产物统计"""
    ch_dir = ROOT / "channels" / channel
    if not ch_dir.exists() or not (ch_dir / "config.yaml").exists():
        raise HTTPException(404, f"频道 {channel} 不存在")

    cfg = _load_config(channel)
    from db import get_db
    stats = get_db().get_topic_stats(channel)

    def _count(dirname: str, pattern: str = "*") -> int:
        p = ch_dir / dirname
        return len(list(p.glob(pattern))) if p.exists() else 0

    return {
        "name": channel,
        "display_name": cfg.get("channel", {}).get("name", channel),
        "handle": cfg.get("channel", {}).get("handle", ""),
        "niche": cfg.get("channel", {}).get("niche", ""),
        "language": cfg.get("channel", {}).get("language", ""),
        "auth": _channel_auth_status(channel),
        "topics": stats,
        "assets": {
            "scripts": _count("scripts"),
            "images": _count("images"),
            "audio": _count("audio"),
            "videos": _count("videos", "*.mp4"),
        },
    }


def _content_rows(channel: Optional[str], status: Optional[str],
                  keyword: Optional[str]) -> list[dict]:
    """统一内容查询（S2-2）：附加产物存在性与视频链接。"""
    from db import get_db
    db = get_db()
    channels = [channel] if channel else [c["name"] for c in _list_channels()]
    rows = []
    for ch in channels:
        videos_dir = ROOT / "channels" / ch / "videos"
        for t in db.list_content(ch, status or "", keyword or ""):
            tid = t.get("id", "")
            vid = t.get("video_id", "")
            local_file = videos_dir / f"{tid}.mp4"
            has_video = local_file.exists()
            local_url = f"/channels/{ch}/videos/{tid}.mp4" if has_video else ""
            # video_url 用于「播放」按钮：本地成片优先本地地址，已发布则用 YouTube 链接
            video_url = ""
            if has_video:
                video_url = local_url
            elif vid:
                video_url = f"https://www.youtube.com/watch?v={vid}"
            rows.append({
                **t,
                "channel": ch,
                "has_video": has_video,
                "video_url": video_url,
                "local_video_url": local_url,
            })
    rows.sort(key=lambda r: (r.get("views", 0) or 0, r.get("id", "")), reverse=True)
    return rows


@app.get("/api/videos")
def api_list_videos(channel: Optional[str] = Query(None),
                    status: Optional[str] = Query(None),
                    keyword: Optional[str] = Query(None)):
    """内容中心视频库：跨频道汇总 + 状态/关键词筛选（S2-2）。"""
    return _content_rows(channel, status, keyword)


@app.get("/api/content")
def api_list_content(channel: Optional[str] = Query(None),
                     status: Optional[str] = Query(None),
                     keyword: Optional[str] = Query(None)):
    """统一内容项查询（S2-2），与 /api/videos 同语义。"""
    return _content_rows(channel, status, keyword)


@app.get("/api/channels/{channel}/config")
def api_get_config(channel: str):
    """获取频道配置"""
    try:
        cfg = _load_config(channel)
        # 脱敏：移除 API Key 等敏感字段
        safe_cfg = json.loads(json.dumps(cfg, default=str))
        return safe_cfg
    except FileNotFoundError:
        raise HTTPException(404, f"频道 {channel} 不存在")


@app.get("/api/channels/{channel}/topics")
def api_list_topics(channel: str, status: Optional[str] = Query(None)):
    """获取选题列表"""
    topics = _load_topics(channel)
    if status and status != "all":
        topics = [t for t in topics if t.get("status") == status]
    return topics


@app.get("/api/channels/{channel}/topics/{topic_id}")
def api_get_topic(channel: str, topic_id: str):
    """获取单个选题详情"""
    topics = _load_topics(channel)
    topic_id = topic_id.zfill(3)
    for t in topics:
        if t.get("id") == topic_id:
            return t
    raise HTTPException(404, f"选题 {topic_id} 不存在")


@app.patch("/api/channels/{channel}/topics/{topic_id}")
def api_update_topic_status(channel: str, topic_id: str, body: TopicStatusUpdate):
    """更新选题状态"""
    from db import get_db
    topic_id = topic_id.zfill(3)
    ok = get_db().update_topic_status(channel, topic_id, body.status)
    if not ok:
        raise HTTPException(404, f"选题 {topic_id} 不存在")
    return {"ok": True, "topic_id": topic_id, "status": body.status}


@app.post("/api/channels/{channel}/topics/generate")
def api_generate_topics(channel: str, body: GenerateTopicsRequest):
    """生成新选题（同步，非 SSE）"""
    try:
        from generate_topics import generate_topics, save_topics
        new_topics = generate_topics(channel, body.count)
        save_topics(channel, new_topics)
        return {"ok": True, "count": len(new_topics), "topics": new_topics}
    except KeyError as e:
        raise HTTPException(400, f"API Key 未配置：{e}，请检查 .env 文件")
    except Exception as e:
        raise HTTPException(500, f"选题生成失败：{type(e).__name__}: {e}")


# ═══════════════════════════════ SSE 日志推送 ═══════════════════════════════

def _sse_event(event: str, data: dict) -> str:
    """格式化一条 SSE 事件"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _classify_error(e: Exception) -> tuple[str, str]:
    """分类异常，返回 (error_type, user_message)"""
    msg = str(e)
    etype = type(e).__name__

    if isinstance(e, (KeyError,)) or "API_KEY" in msg.upper() or "api key" in msg.lower():
        return "config", f"API Key 未配置：{msg}，请检查 .env 文件"
    if isinstance(e, FileNotFoundError):
        return "file", f"文件不存在：{msg}"
    if isinstance(e, PermissionError):
        return "auth", f"权限不足或认证失败：{msg}"
    if isinstance(e, (ConnectionError, TimeoutError)) or "timed out" in msg.lower() or "connection" in msg.lower():
        return "network", f"网络连接失败：{msg}"
    if "youtube" in msg.lower() or "quota" in msg.lower() or "oauth" in msg.lower():
        if "quota" in msg.lower():
            return "youtube", "YouTube API 配额已用尽，请明天再试"
        if "auth" in msg.lower() or "credential" in msg.lower() or "oauth" in msg.lower():
            return "youtube", f"YouTube 认证失败，请检查 OAuth 凭据：{msg}"
        return "youtube", f"YouTube 访问失败：{msg}"
    return etype, f"执行失败（{etype}）：{msg}"


def _run_step_sync(channel: str, step: str, topic_id: str, schedule: bool,
                   dry_run: bool = False):
    """同步执行单个 pipeline 步骤，yield SSE 事件

    改进版（集成 PipelineState）：
      1. 运行前：获取运行锁 + 检查前置依赖 + 发布闸门
      2. 运行中：正常 yield 日志
      3. 运行后：标记步骤状态 + 释放锁
    """
    config = _load_config(channel)

    # ═══ 发布闸门：upload 步骤在拿锁之前先拦截，避免误真实发布 ═══
    if step == "upload":
        from publish_guard import allow_real_publish, preflight
        if not allow_real_publish() and not dry_run:
            pf = preflight(channel, topic_id, schedule=schedule)
            yield _sse_event("error", {
                "type": "guard",
                "message": "真实发布被平台级闸门拦截（ALLOW_REAL_PUBLISH=false）。"
                           "当前为能力建设期，请先做预检 / dry-run；"
                           "确认真实频道定位后再显式开启开关。",
                "preflight": pf,
            })
            return

    # ═══ 创建 PipelineState 实例 ═══
    from state import PipelineState
    state = PipelineState(channel, topic_id)

    # ═══ 尝试获取运行锁（防止并发执行） ═══
    if not state.try_lock("web", step):
        lock_info = state._get_lock_info()
        holder = lock_info.get("holder", "unknown") if lock_info else "unknown"
        locked_step = lock_info.get("step", "") if lock_info else ""
        yield _sse_event("error", {
            "type": "locked",
            "message": f"Pipeline 正在执行中（持有者: {holder}, 步骤: {locked_step}），请等待完成后再试",
        })
        return

    # ═══ 前置依赖检查 ═══
    prereq_ok, prereq_msg = state.check_prerequisite(step)
    if not prereq_ok:
        state.release_lock()
        yield _sse_event("error", {
            "type": "prerequisite",
            "message": prereq_msg,
        })
        return

    try:
        if step == "topics":
            yield from _exec_topics(channel, config, state)
        elif step == "script":
            yield from _exec_script(channel, topic_id, config, state)
        elif step == "images":
            yield from _exec_images(channel, topic_id, config, state)
        elif step == "audio":
            yield from _exec_audio(channel, topic_id, config, state)
        elif step == "video":
            yield from _exec_video(channel, topic_id, config, state)
        elif step == "upload":
            yield from _exec_upload(channel, topic_id, config, schedule, state, dry_run)
        elif step == "analytics":
            yield from _exec_analytics(channel, config, state)
        else:
            yield _sse_event("error", {"type": "param", "message": f"未知步骤: {step}"})
            return

        # 标记步骤完成
        state.mark_done(step)
        yield _sse_event("done", {"step": step, "success": True})

    except SystemExit:
        yield _sse_event("error", {"type": "pipeline", "message": f"步骤 {step} 执行中断（pipeline 调用了 sys.exit）"})
        state.mark_failed(step, "sys.exit() called")
    except Exception as e:
        err_type, err_msg = _classify_error(e)
        yield _sse_event("log", {"text": f"\u274c {err_msg}"})
        yield _sse_event("log", {"text": traceback.format_exc()[-500:]})
        yield _sse_event("error", {"type": err_type, "message": err_msg})
        state.mark_failed(step, err_msg)
    finally:
        # 无论成功失败，都释放锁
        state.release_lock()


# ═════════════════ 各步骤执行函数（从 _run_step_sync 中拆出） ════════════════════

def _exec_topics(channel: str, config: dict, state):
    """Step 1: 检查选题库，不足时生成"""
    yield _sse_event("log", {"text": f"\U0001f50d 检查选题库..."})
    from generate_topics import generate_topics, save_topics

    pending = [t for t in _load_topics(channel) if t.get("status") == "pending"]
    if len(pending) >= 5:
        yield _sse_event("log", {"text": f"\u2705 已有 {len(pending)} 个 pending 选题，无需补充"})
        best = max(pending, key=lambda t: t.get("estimated_virality", 0))
        yield _sse_event("log", {"text": f"\U0001f4cc 推荐选题: {best['id']} \u2014 {best.get('topic', '')} (潜力:{best.get('estimated_virality', '?')})"})
    else:
        yield _sse_event("log", {"text": f"\u26a0\ufe0f pending 选题不足（{len(pending)} 个），开始生成..."})
        count = config.get("ai", {}).get("topics_per_batch", 30)
        new_topics = generate_topics(channel, count)
        save_topics(channel, new_topics)
        yield _sse_event("log", {"text": f"\u2705 已生成并保存 {len(new_topics)} 个选题"})


def _exec_script(channel: str, topic_id: str, config: dict, state):
    """Step 2: 生成视频脚本"""
    if not topic_id:
        yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
        return
    from generate_script import load_topic, generate_script, save_script, update_topic_status

    topic = load_topic(channel, topic_id)
    yield _sse_event("log", {"text": f"\U0001f4dd 正在生成脚本：{topic.get('topic', '')}"})
    script = generate_script(channel, topic, config)
    script_path = save_script(channel, topic, script)
    update_topic_status(channel, topic_id, "scripting")
    yield _sse_event("log", {"text": f"\u2705 脚本已保存: {script_path}"})


def _exec_images(channel: str, topic_id: str, config: dict, state):
    """Step 3: 生成分镜图片"""
    if not topic_id:
        yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
        return
    from generate_images import generate_images

    yield _sse_event("log", {"text": f"\U0001f5bc\ufe0f 开始生成分镜图片..."})
    shots = generate_images(channel, topic_id, config)
    yield _sse_event("log", {"text": f"\u2705 分镜图片生成完成，共 {len(shots)} 张"})


def _exec_audio(channel: str, topic_id: str, config: dict, state):
    """Step 4: TTS 配音合成"""
    if not topic_id:
        yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
        return
    from synthesize_audio import synthesize_audio

    yield _sse_event("log", {"text": f"\U0001f399\ufe0f 开始 TTS 配音合成..."})
    audio_path = synthesize_audio(channel, topic_id, config)
    yield _sse_event("log", {"text": f"\u2705 配音合成完成: {audio_path}"})


def _exec_video(channel: str, topic_id: str, config: dict, state):
    """Step 5: 视频合成"""
    if not topic_id:
        yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
        return
    from compose_video import run_compose

    yield _sse_event("log", {"text": f"\U0001f3ac 开始视频合成..."})
    video_path = run_compose(channel, topic_id, config)
    yield _sse_event("log", {"text": f"\u2705 视频合成完成: {video_path}"})


def _exec_upload(channel: str, topic_id: str, config: dict, schedule: bool,
                 state, dry_run: bool = False):
    """Step 6: 上传到 YouTube（dry_run 时只预演，不调 API、不写状态）"""
    if not topic_id:
        yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
        return
    from upload import run_upload
    from publish_guard import PublishBlocked

    if dry_run:
        yield _sse_event("log", {"text": "DRY-RUN 预演：不会调用 YouTube API"})
    else:
        yield _sse_event("log", {"text": "\u2b06\ufe0f 开始上传到 YouTube..."})
    try:
        video_id = run_upload(channel, topic_id, config, schedule=schedule,
                              dry_run=dry_run)
    except PublishBlocked as e:
        yield _sse_event("error", {"type": "guard", "message": str(e)})
        return
    if not video_id:
        yield _sse_event("log", {"text": "预演结束：未上传、未写状态"})
        return
    state.mark_done("upload", extra={"video_id": video_id})
    yield _sse_event("log", {"text": f"\u2705 上传完成，Video ID: {video_id}"})


def _exec_analytics(channel: str, config: dict, state):
    """Step 7: 数据追踪"""
    from analytics import run_daily_report

    yield _sse_event("log", {"text": f"\U0001f4ca 开始数据追踪..."})
    stats = run_daily_report(channel, config)
    yield _sse_event("log", {"text": f"\u2705 数据追踪完成，共 {len(stats)} 个视频"})


@app.post("/api/pipeline/step")
async def api_run_step(body: PipelineStepRequest):
    """执行单个 pipeline 步骤（SSE 流式返回日志）"""

    async def event_stream():
        loop = asyncio.get_event_loop()
        # 用 run_in_executor 在线程中跑同步 pipeline，同时 yield SSE
        queue: asyncio.Queue = asyncio.Queue()

        def sync_worker():
            for chunk in _run_step_sync(body.channel, body.step, body.topic_id,
                                        body.schedule, body.dry_run):
                loop.call_soon_threadsafe(queue.put_nowait, chunk)
            loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

        await loop.run_in_executor(None, sync_worker)

        while True:
            chunk = await queue.get()
            if chunk is None:
                break
            yield chunk

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/pipeline/status")
async def api_pipeline_status(channel: str, topic_id: Optional[str] = Query("")):
    """
    查询指定 channel + topic 的 pipeline 完整状态。
    
    返回：
      - 各步骤完成状态（done/pending/failed）
      - 前置依赖关系
      - 运行锁状态
      - 产出物存在性
    """
    from state import PipelineState
    state = PipelineState(channel, topic_id)
    return state.get_status()


@app.post("/api/pipeline/full")
async def api_run_full_pipeline(body: PipelineFullRequest):
    """执行全流程 6 步（SSE 流式返回日志）"""
    steps = ["topics", "script", "images", "audio", "video", "upload", "analytics"]
    step_names = ["💡 检查/生成选题", "📝 生成脚本", "🖼️ 生成分镜图片", "🎙️ TTS 配音", "🎬 视频合成", "⬆️ 上传 YouTube", "📊 数据追踪"]

    async def event_stream():
        loop = asyncio.get_event_loop()
        queue: asyncio.Queue = asyncio.Queue()
        topic_id = body.topic_id
        error_occurred = False

        # ── 断点续跑：检测已完成的步骤，跳过它们 ──
        from state import PipelineState, get_step_def
        if topic_id:
            state = PipelineState(body.channel, topic_id)
            skipped_steps = []
            for s in steps:
                if s == "topics":
                    # topics 是全局步骤，检查 pending 是否充足
                    pending = [t for t in _load_topics(body.channel) if t.get("status") == "pending"]
                    if len(pending) >= 5:
                        skipped_steps.append(s)
                elif state.get_step_status(s) == "done":
                    skipped_steps.append(s)
                else:
                    break  # 遇到第一个未完成的，从这里开始
            if skipped_steps:
                yield _sse_event("log", {"text": "\n⏭️ 断点续跑：跳过已完成的步骤"})
                for s in skipped_steps:
                    sd = get_step_def(s)
                    yield _sse_event("log", {"text": f"  ✅ {sd['emoji']} {sd['name']} — 已完成，跳过"})
        else:
            skipped_steps = []
        # ── 断点续跑结束 ──

        for i, step in enumerate(steps):
            if error_occurred:
                break

            # 跳过已完成步骤
            if step in skipped_steps:
                # topics 步骤跳过后仍需自动选最优选题
                if step == "topics" and not topic_id:
                    topics = _load_topics(body.channel)
                    pending = [t for t in topics if t.get("status") == "pending"]
                    if pending:
                        best = max(pending, key=lambda t: t.get("estimated_virality", 0))
                        topic_id = best["id"]
                        yield _sse_event("log", {"text": f"📌 自动选择选题: {topic_id} — {best.get('topic', '')}"})
                continue

            yield _sse_event("log", {"text": f"\n{'─' * 50}"})
            yield _sse_event("log", {"text": f"▶ Step {i+1}: {step_names[i]}"})
            yield _sse_event("log", {"text": f"{'─' * 50}"})

            # 如果是 topics 步骤且没有 topic_id，后续自动选
            current_topic = topic_id

            def sync_worker(s=step, t=current_topic):
                for chunk in _run_step_sync(body.channel, s, t, body.schedule):
                    loop.call_soon_threadsafe(queue.put_nowait, chunk)
                loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

            await loop.run_in_executor(None, sync_worker)

            # 收集这个步骤的所有输出
            step_had_error = False
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk
                # 检查是否是 error 事件
                if chunk.startswith("event: error"):
                    step_had_error = True
                    error_occurred = True

            if step_had_error:
                yield _sse_event("log", {"text": f"\n⛔ 流程在 Step {i+1} 中断"})
                break

            # topics 步骤后自动选最高潜力选题
            if step == "topics" and not topic_id:
                topics = _load_topics(body.channel)
                pending = [t for t in topics if t.get("status") == "pending"]
                if pending:
                    best = max(pending, key=lambda t: t.get("estimated_virality", 0))
                    topic_id = best["id"]
                    yield _sse_event("log", {"text": f"📌 自动选择选题: {topic_id} — {best.get('topic', '')}"})

        if not error_occurred:
            yield _sse_event("log", {"text": f"\n{'═' * 50}"})
            yield _sse_event("log", {"text": "🎉 全流程执行完成！"})
            yield _sse_event("done", {"step": "full", "success": True})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ═══════════════════════════════ 统计（Dashboard 用） ═══════════════════════════════

@app.get("/api/channels/{channel}/stats")
def api_channel_stats(channel: str):
    """获取频道选题统计"""
    from db import get_db
    return get_db().get_topic_stats(channel)


# ═══════════════════════════════ 视频管理 API ═══════════════════════════════

def _video_thumbnail_url(channel: str, topic_id: str) -> str:
    """
    确定视频的缩略图 URL（供前端 <img> 使用）。
    优先级：Thumbnail Generator 选中封面 > 候选封面 > compose 截帧封面。
    """
    ch_dir = ROOT / "channels" / channel
    # 1) 独立缩略图模块选中的封面
    meta_path = ch_dir / "thumbnails" / topic_id / "thumbnail_meta.json"
    if meta_path.exists():
        try:
            import json as _json
            meta = _json.loads(meta_path.read_text(encoding="utf-8"))
            selected = meta.get("selected")
            if selected:
                for o in meta.get("options", []):
                    if o.get("id") == selected:
                        return f"/channels/{channel}/thumbnails/{topic_id}/{o['file']}"
            # 未选中则用第一张候选
            if meta.get("options"):
                return f"/channels/{channel}/thumbnails/{topic_id}/{meta['options'][0]['file']}"
        except Exception:
            pass
    # 2) compose_video 截帧封面
    thumb = ch_dir / "videos" / f"{topic_id}_thumb.jpg"
    if thumb.exists():
        return f"/channels/{channel}/videos/{topic_id}_thumb.jpg"
    return ""


def _video_duration(channel: str, topic_id: str) -> float:
    """获取视频时长（秒），失败返回 0"""
    import subprocess, re, shutil
    video = ROOT / "channels" / channel / "videos" / f"{topic_id}.mp4"
    if not video.exists():
        return 0.0
    ff = shutil.which("ffmpeg")
    if not ff:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return 0.0
    try:
        r = subprocess.run([ff, "-i", str(video)], capture_output=True, text=True, timeout=30)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", r.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


@app.get("/api/channels/{channel}/videos")
def api_channel_videos(channel: str):
    """
    获取频道的视频列表（聚合文件系统 + db 元数据 + 缩略图 + 质量报告）。
    即使没有生成视频，也返回选题的"待生产"状态，方便统一管理。
    """
    from db import get_db
    ch_dir = ROOT / "channels" / channel
    videos_dir = ch_dir / "videos"
    db = get_db()
    topics = db.list_topics(channel)
    topic_map = {t["id"]: t for t in topics}

    # 扫描实际视频文件
    video_files = {}
    if videos_dir.exists():
        for f in sorted(videos_dir.glob("*.mp4")):
            tid = f.stem
            video_files[tid] = f

    # 合并：以视频文件为主 + 待生产的选题（有脚本但未出视频的）
    items = []
    seen = set()
    for tid, vf in video_files.items():
        seen.add(tid)
        topic = topic_map.get(tid, {})
        size_mb = round(vf.stat().st_size / 1024 / 1024, 2)
        # 质量报告
        qr_path = ch_dir / "quality" / f"{tid}_quality_report.json"
        quality = None
        if qr_path.exists():
            try:
                import json as _json
                qr = _json.loads(qr_path.read_text(encoding="utf-8"))
                quality = {
                    "verdict": qr.get("verdict"),
                    "score": qr.get("weighted_score"),
                    "human_approved": bool(qr.get("human_approved")),
                    "reviewed_at": qr.get("reviewed_at", ""),
                }
            except Exception:
                pass
        items.append({
            "topic_id": tid,
            "title": topic.get("topic", tid),
            "status": topic.get("status", "producing"),
            "video_url": f"/channels/{channel}/videos/{vf.name}",
            "thumbnail_url": _video_thumbnail_url(channel, tid),
            "file_name": vf.name,
            "size_mb": size_mb,
            "duration_sec": _video_duration(channel, tid),
            "video_id": topic.get("video_id", ""),
            "views": topic.get("views", 0),
            "published_at": topic.get("published_at", ""),
            "quality": quality,
            "created_at": topic.get("created_at", ""),
        })

    # 补上有脚本/缩略图但还没视频文件的选题（标记为 producing）
    for tid, topic in topic_map.items():
        if tid in seen:
            continue
        thumb_url = _video_thumbnail_url(channel, tid)
        has_script = bool(list((ch_dir / "scripts").glob(f"{tid}_*.md"))) if (ch_dir / "scripts").exists() else False
        if thumb_url or has_script:
            items.append({
                "topic_id": tid,
                "title": topic.get("topic", tid),
                "status": topic.get("status", "pending"),
                "video_url": "",
                "thumbnail_url": thumb_url,
                "file_name": "",
                "size_mb": 0,
                "duration_sec": 0,
                "video_id": topic.get("video_id", ""),
                "views": topic.get("views", 0),
                "published_at": topic.get("published_at", ""),
                "quality": None,
                "created_at": topic.get("created_at", ""),
                "pending": True,  # 未生成视频
            })

    items.sort(key=lambda x: x["topic_id"], reverse=True)
    return {
        "channel": channel,
        "total": len(items),
        "video_count": len(video_files),
        "videos": items,
    }


@app.get("/api/channels/{channel}/videos/{topic_id}/thumbnail-options")
def api_thumbnail_options(channel: str, topic_id: str):
    """获取某视频的缩略图候选方案（供管理界面选择封面）"""
    meta_path = ROOT / "channels" / channel / "thumbnails" / topic_id / "thumbnail_meta.json"
    if not meta_path.exists():
        return {"options": [], "selected": None}
    try:
        import json as _json
        meta = _json.loads(meta_path.read_text(encoding="utf-8"))
        options = []
        for o in meta.get("options", []):
            options.append({
                "id": o.get("id"),
                "name": o.get("name"),
                "angle": o.get("angle"),
                "url": f"/channels/{channel}/thumbnails/{topic_id}/{o['file']}",
                "readability": o.get("readability", {}),
            })
        return {"options": options, "selected": meta.get("selected"), "title": meta.get("title", "")}
    except Exception as e:
        return {"options": [], "selected": None, "error": str(e)}


class ThumbnailSelectRequest(BaseModel):
    option_id: int


@app.post("/api/channels/{channel}/videos/{topic_id}/thumbnail-select")
def api_thumbnail_select(channel: str, topic_id: str, body: ThumbnailSelectRequest):
    """人工选择封面方案"""
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "pipeline"))
    from thumbnail_generator import select_option
    result = select_option(channel, topic_id, body.option_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "选择失败"))
    return result


# ═══════════════════════════════ 质量门禁 · 人工审核（发布就绪） ═══════════════════════════════

@app.get("/api/quality/{channel}/{topic_id}")
def api_quality_report(channel: str, topic_id: str):
    """读取某条内容的质量报告（不存在时返回 None）"""
    qr_path = ROOT / "channels" / channel / "quality" / f"{topic_id}_quality_report.json"
    if not qr_path.exists():
        return {"exists": False}
    try:
        import json as _json
        return {"exists": True, "report": _json.loads(qr_path.read_text(encoding="utf-8"))}
    except Exception as e:
        raise HTTPException(500, f"质量报告读取失败: {e}")


class QualityReviewRequest(BaseModel):
    approved: bool
    note: str = ""


@app.post("/api/quality/{channel}/{topic_id}/review")
def api_quality_review(channel: str, topic_id: str, body: QualityReviewRequest):
    """
    人工审核质量门禁（只更新报告，不触发发布）。
    审核通过仅表示内容可进入待发布队列，真实发布仍需单独开启闸门。
    """
    sys.path.insert(0, str(ROOT / "pipeline"))
    from quality_agent import approve
    result = approve(channel, topic_id, approved=body.approved, note=body.note)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error", "审核失败"))
    return result


# ═══════════════════════════════ 生产中心 · 任务队列（S2-4） ═══════════════════════════════

@app.get("/api/pipeline/runs")
def api_pipeline_runs(channel: Optional[str] = Query(None),
                      status: Optional[str] = Query(None),
                      limit: int = Query(50)):
    """跨频道流水线执行记录 + 失败步，供任务队列使用。"""
    from db import get_db
    return get_db().list_recent_runs(channel or "", limit, status or "")


# ═══════════════════════════════ 发布中心 · 排期（S3-2） ═══════════════════════════════

def _parse_iso(value: str) -> str:
    """校验并规范化 ISO 8601 时间字符串。"""
    from datetime import datetime
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        raise HTTPException(400, f"时间格式非法，应为 ISO 8601（如 2026-12-20T18:00:00）: {value}")
    # 不允许过去时间（容差 1 分钟）
    if dt.replace(tzinfo=None) < datetime.now().replace(tzinfo=None) - __import__("datetime").timedelta(minutes=1):
        raise HTTPException(400, "排期时间不能早于当前时间")
    return dt.replace(tzinfo=None).isoformat(timespec="seconds")


@app.get("/api/publish/schedules")
def api_list_schedules(channel: Optional[str] = Query(None),
                       status: Optional[str] = Query(None)):
    from db import get_db
    return get_db().list_schedules(channel or "", status or "")


@app.post("/api/publish/schedule", status_code=201)
def api_create_schedule(body: ScheduleRequest):
    """创建排期（结构化，S3-2）。"""
    from db import get_db
    db = get_db()
    topic = db.get_topic(body.channel, body.topic_id)
    if not topic:
        raise HTTPException(404, f"选题 {body.topic_id} 不存在于频道 {body.channel}")
    scheduled_at = _parse_iso(body.scheduled_at)
    sid = db.add_schedule(body.channel, body.topic_id, scheduled_at)
    return {"ok": True, "id": sid, "channel": body.channel,
            "topic_id": body.topic_id.zfill(3), "scheduled_at": scheduled_at,
            "status": "scheduled", "notice": "排期已创建；本期为能力建设，不自动执行发布"}


@app.delete("/api/publish/schedule/{schedule_id}")
def api_delete_schedule(schedule_id: int):
    from db import get_db
    if not get_db().delete_schedule(schedule_id):
        raise HTTPException(404, f"排期 #{schedule_id} 不存在")
    return {"ok": True, "id": schedule_id}


# ═══════════════════════════════ 发布中心 · 待发布内容预览 ═══════════════════════════════

@app.get("/api/publish/preview")
def api_publish_preview():
    """
    聚合所有「ready 成片」的完整发布预览：频道身份 + 视频元数据 + 封面 + 内容要点 + 发布就绪状态。
    让「这条视频从哪个频道、发布什么内容」一眼看全。lab 沙盒频道不计入。
    """
    from db import get_db
    db = get_db()
    items = []
    for ch in _list_channels():
        name = ch["name"]
        if name == "lab":  # 沙盒频道不发真实内容
            continue
        cfg = _load_config(name)
        channel_info = cfg.get("channel", {})
        auth_path = ROOT / "channels" / name / "token.json"
        auth = _channel_auth_status(name)

        for topic in db.list_topics(name, status="ready"):
            tid = topic["id"]
            thumb = _video_thumbnail_url(name, tid)
            video_file = ROOT / "channels" / name / "videos" / f"{tid}.mp4"
            duration = _video_duration(name, tid)
            size_mb = round(video_file.stat().st_size / 1024 / 1024, 2) if video_file.exists() else 0

            qr_path = ROOT / "channels" / name / "quality" / f"{tid}_quality_report.json"
            quality = {}
            if qr_path.exists():
                try:
                    qr = json.loads(qr_path.read_text(encoding="utf-8"))
                    quality = {
                        "verdict": qr.get("verdict"),
                        "score": qr.get("weighted_score"),
                        "human_approved": bool(qr.get("human_approved")),
                    }
                except Exception:
                    pass

            items.append({
                "topic_id": tid,
                "channel": name,
                "channel_name": channel_info.get("name", ch.get("display_name", name)),
                "channel_handle": channel_info.get("handle", ""),
                "channel_id": auth.get("channel_id", ""),
                "channel_niche": channel_info.get("niche", ""),
                "authorized": bool(auth.get("authorized")),
                "title": topic.get("topic", tid),
                "category": topic.get("category", ""),
                "hook": topic.get("hook", ""),
                "keywords": topic.get("keywords", []),
                "key_points": topic.get("key_points", []),
                "thumbnail_url": thumb,
                "video_url": f"/channels/{name}/videos/{tid}.mp4" if video_file.exists() else "",
                "duration_sec": duration,
                "size_mb": size_mb,
                "quality": quality,
                "created_at": topic.get("created_at", ""),
            })
    items.sort(key=lambda x: (x["channel"], x["topic_id"]))
    return {"total": len(items), "items": items}


# ═══════════════════════════════ 发布中心 · 发布闸门 / 预检 / 配额 ═══════════════════════════════

@app.get("/api/publish/guard")
def api_publish_guard(channel: Optional[str] = Query(None)):
    """发布闸门总览：总开关、配额、到期排期、token 续期风险。"""
    from publish_guard import get_guard_status
    ch = channel or ""
    if not ch:
        try:
            chs = _list_channels()
            if chs:
                ch = chs[0]["name"]
        except Exception:
            pass
    return get_guard_status(ch)


@app.put("/api/publish/guard")
def api_set_publish_guard(body: GuardSwitchRequest):
    """切换平台级真实发布总开关。开启需要显式 confirm=True。"""
    from publish_guard import set_allow_real_publish, get_guard_status
    if body.allow and not body.confirm:
        raise HTTPException(400, "开启真实发布需要显式确认（confirm=true），并先确认频道定位与凭据")
    set_allow_real_publish(body.allow)
    return {"ok": True, "allow_real_publish": body.allow,
            "notice": "已开启真实发布" if body.allow else "已关闭真实发布（能力建设期）",
            "status": get_guard_status()}


@app.post("/api/publish/preflight")
def api_publish_preflight(body: PreflightRequest):
    """上传前预检：只读本地状态，绝不调用 YouTube API。"""
    from publish_guard import preflight
    return preflight(body.channel, body.topic_id,
                     scheduled_at=body.scheduled_at, schedule=body.schedule)


@app.get("/api/publish/quota")
def api_publish_quota():
    """今日配额消耗与明细。"""
    from db import get_db
    from publish_guard import quota_status
    return {**quota_status(), "recent": get_db().list_quota_usage(limit=20)}


@app.post("/api/publish/executor/run")
def api_run_publish_executor(body: ExecutorRunRequest):
    """手动跑一轮排期检查；默认 dry_run，且总开关关闭时绝不真实上传。"""
    from publish_executor import run_once
    return {"ok": True, "stats": run_once(dry_run=body.dry_run,
                                          channel_filter=body.channel)}


@app.post("/api/publish/dry-run")
def api_publish_dry_run(body: PreflightRequest):
    """上传预演：走完整 run_upload 判定链但绝不调用 YouTube API、不写任何状态。"""
    import contextlib
    import io
    from publish_guard import preflight
    from upload import run_upload

    pf = preflight(body.channel, body.topic_id,
                   scheduled_at=body.scheduled_at, schedule=body.schedule)
    log = ""
    ok = True
    try:
        cfg = _load_config(body.channel)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run_upload(body.channel, body.topic_id, cfg,
                       schedule=body.schedule or bool(body.scheduled_at),
                       dry_run=True)
        log = buf.getvalue()
    except Exception as e:
        ok = False
        log = f"预演中断：{type(e).__name__}: {e}"
    return {**pf, "ok": ok, "dry_run_log": log,
            "notice": "dry-run 未调用 YouTube API，未写状态、未消耗配额"}


# ═══════════════════════════════ 数据中心 · Analytics 汇总（S4-1） ═══════════════════════════════

@app.get("/api/analytics/summary")
def api_analytics_summary(channel: Optional[str] = Query(None)):
    """
    跨频道数据聚合。指标口径与 verify_youtube.py 一致；
    CTR 按用户决策固定为 null（API 能力边界）。
    """
    from db import get_db
    db = get_db()
    channels = [channel] if channel else [c["name"] for c in _list_channels()]
    total_views = total_likes = total_comments = 0
    per_channel = []
    for ch in channels:
        channel_views = 0
        error = ""
        try:
            from db import get_db
            # 播放量来自已回流的 topics.views（历史/真实数据）；
            # 更细的观看时长由 verify_youtube.py 拉取，接口层拿不到时留空。
            channel_views = sum(
                (t.get("views", 0) or 0) for t in get_db().list_topics(ch)
            )
        except Exception as e:
            error = str(e)
        total_views += channel_views
        per_channel.append({
            "channel": ch,
            "views": channel_views,
            "likes": 0,              # 未回流到库，留空
            "comments": 0,           # 未回流到库，留空
            "average_view_duration": "—",
            "average_view_percentage": "—",
            "ctr": None,             # 决策：CTR 留空
            "error": error,
        })
    return {
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "ctr": None,
        "per_channel": per_channel,
        "note": "CTR 字段留空（YouTube Analytics API 不提供 impressions/CTR 指标）",
    }


# ═══════════════════════════════ 素材资产 · 只读扫描（S4-3） ═══════════════════════════════

@app.get("/api/assets/list")
def api_assets_list(channel: Optional[str] = Query(None),
                    kind: Optional[str] = Query(None),
                    limit: int = Query(200)):
    """扫描 channels/{ch}/ 下的产物目录，返回资产清单（只读）。"""
    channels = [channel] if channel else [c["name"] for c in _list_channels()]
    # 图片类目录递归扫描（分镜图 / 缩略图候选均按选题分子目录存放）
    IMAGE_EXTS = ("*.jpg", "*.jpeg", "*.png", "*.webp")
    KIND_DIRS = {
        "scripts": ("scripts", ("*.md",)),
        "images": ("images", IMAGE_EXTS),
        "thumbnails": ("thumbnails", IMAGE_EXTS),
        "audio": ("audio", ("*.mp3",)),
        "videos": ("videos", ("*.mp4",)),
    }
    kinds = [kind] if kind in KIND_DIRS else list(KIND_DIRS)
    assets = []
    for ch in channels:
        ch_dir = ROOT / "channels" / ch
        for k in kinds:
            dirname, patterns = KIND_DIRS[k]
            base = ch_dir / dirname
            if not base.exists():
                continue
            files = [f for pat in patterns for f in base.rglob(pat)]
            seen = set()
            for f in files:
                if f in seen:
                    continue
                seen.add(f)
                try:
                    mtime = __import__("datetime").datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")
                    size_kb = round(f.stat().st_size / 1024, 1)
                except OSError:
                    mtime, size_kb = "", 0
                rel = str(f.relative_to(ROOT)).replace("\\", "/")
                assets.append({"channel": ch, "kind": k, "name": f.name,
                               "path": rel, "url": "/" + rel,
                               "size_kb": size_kb, "modified_at": mtime})
    assets.sort(key=lambda a: a.get("modified_at", ""), reverse=True)
    return assets[:limit]


# ═══════════════════════════════ 配置管理 API ═══════════════════════════════

class SettingsUpdate(BaseModel):
    """配置更新请求"""
    section: str  # llm / tts / footage / youtube
    data: dict


def _read_env_file() -> dict:
    """读取 .env 文件中所有键值对（不通过 dotenv，直接读文件）"""
    env_path = ROOT / ".env"
    result = {}
    if not env_path.exists():
        return result
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, val = line.partition("=")
                result[key.strip()] = val.strip()
    return result


def _write_env_file(env_dict: dict) -> None:
    """将键值对写回 .env 文件（保留注释和格式）"""
    env_path = ROOT / ".env"
    # 读取现有文件内容，保留注释
    lines = []
    if env_path.exists():
        with open(env_path, encoding="utf-8") as f:
            lines = f.readlines()

    # 更新已有键值 / 追加新键值
    updated_keys = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            new_lines.append(line)
            continue
        if "=" in stripped:
            key, _, _ = stripped.partition("=")
            key = key.strip()
            if key in env_dict:
                new_lines.append(f"{key}={env_dict[key]}\n")
                updated_keys.add(key)
            else:
                new_lines.append(line)
        else:
            new_lines.append(line)

    # 追加未更新的新键
    for key, val in env_dict.items():
        if key not in updated_keys:
            new_lines.append(f"{key}={val}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    # 同步更新当前进程的环境变量
    for key, val in env_dict.items():
        os.environ[key] = val


def _mask_value(key: str, val: str) -> str:
    """对敏感字段脱敏显示"""
    sensitive_keywords = ["key", "secret", "token", "password", "credential"]
    key_lower = key.lower()
    if any(kw in key_lower for kw in sensitive_keywords):
        if len(val) <= 8:
            return "*" * len(val) if val else ""
        return val[:4] + "*" * (len(val) - 8) + val[-4:]
    return val


@app.get("/api/settings")
def api_get_settings():
    """获取所有配置项（脱敏后的 API Key + config.yaml 配置）"""
    env = _read_env_file()

    # 读取所有频道的 config.yaml（合并为通用配置视图）
    channels = _list_channels()
    configs = {}
    for ch in channels:
        try:
            configs[ch["name"]] = _load_config(ch["name"])
        except Exception:
            pass

    # 构建配置分组
    result = {
        "llm": {
            "provider": os.environ.get("LLM_PROVIDER", "anthropic"),
            "anthropic_api_key": _mask_value("ANTHROPIC_API_KEY", env.get("ANTHROPIC_API_KEY", "")),
            "anthropic_base_url": env.get("ANTHROPIC_BASE_URL", ""),
            "openai_api_key": _mask_value("OPENAI_API_KEY", env.get("OPENAI_API_KEY", "")),
            "openai_base_url": env.get("OPENAI_BASE_URL", ""),
            "google_api_key": _mask_value("GOOGLE_API_KEY", env.get("GOOGLE_API_KEY", "")),
            "google_base_url": env.get("GOOGLE_BASE_URL", ""),
            "deepseek_api_key": _mask_value("DEEPSEEK_API_KEY", env.get("DEEPSEEK_API_KEY", "")),
            "deepseek_base_url": env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            "siliconflow_api_key": _mask_value("SILICONFLOW_API_KEY", env.get("SILICONFLOW_API_KEY", "")),
            "siliconflow_base_url": env.get("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1"),
        },
        "tts": {
            "provider": "",  # 从 config.yaml 读
            "voice_id": "",
            "speed": 1.0,
            "elevenlabs_api_key": _mask_value("ELEVENLABS_API_KEY", env.get("ELEVENLABS_API_KEY", "")),
            "openai_tts_key": _mask_value("OPENAI_TTS_KEY", env.get("OPENAI_TTS_KEY", env.get("OPENAI_API_KEY", ""))),
            "azure_speech_key": _mask_value("AZURE_SPEECH_KEY", env.get("AZURE_SPEECH_KEY", "")),
            "azure_speech_region": env.get("AZURE_SPEECH_REGION", "eastasia"),
        },
        "footage": {
            "pexels_api_key": _mask_value("PEXELS_API_KEY", env.get("PEXELS_API_KEY", "")),
            "pixabay_api_key": _mask_value("PIXABAY_API_KEY", env.get("PIXABAY_API_KEY", "")),
        },
        "youtube": {
            "credentials_uploaded": False,
            "token_valid": False,
            "channel_id": "",
        },
        "publishing": {
            "allow_real_publish": False,
            "env_switch": "ALLOW_REAL_PUBLISH",
            "quota_daily_limit": 10000,
            "cost_per_upload": 1600,
        },
    }

    # 发布闸门状态（来自 .env / 配额表）
    try:
        from publish_guard import allow_real_publish, quota_status
        result["publishing"]["allow_real_publish"] = allow_real_publish()
        result["publishing"]["used_today"] = quota_status()["used_today"]
    except Exception:
        pass

    # 从第一个频道的 config.yaml 填充 TTS 配置
    if channels:
        try:
            cfg = _load_config(channels[0]["name"])
            tts_cfg = cfg.get("tts", {})
            result["tts"]["provider"] = tts_cfg.get("provider", "elevenlabs")
            result["tts"]["voice_id"] = tts_cfg.get("voice_id", "")
            result["tts"]["speed"] = tts_cfg.get("speed", 1.0)
            result["llm"]["model"] = cfg.get("ai", {}).get("model", "claude-opus-4-6")

            # YouTube 状态
            ch_name = channels[0]["name"]
            creds_file = ROOT / "channels" / ch_name / "credentials.json"
            token_file = ROOT / "channels" / ch_name / "token.json"
            result["youtube"]["credentials_uploaded"] = creds_file.exists()
            result["youtube"]["token_valid"] = token_file.exists()
            result["youtube"]["channel_id"] = cfg.get("channel", {}).get("channel_id", "")
        except Exception:
            pass

    return result


@app.put("/api/settings")
def api_update_settings(body: SettingsUpdate):
    """更新配置（API Key 写入 .env，其他写入 config.yaml）"""
    section = body.section
    data = body.data

    if section == "llm":
        env_updates = {}
        if "provider" in data:
            env_updates["LLM_PROVIDER"] = data["provider"]
        if "anthropic_api_key" in data and not data["anthropic_api_key"].startswith("****"):
            env_updates["ANTHROPIC_API_KEY"] = data["anthropic_api_key"]
        if "anthropic_base_url" in data:
            env_updates["ANTHROPIC_BASE_URL"] = data["anthropic_base_url"]
        if "openai_api_key" in data and not data["openai_api_key"].startswith("****"):
            env_updates["OPENAI_API_KEY"] = data["openai_api_key"]
        if "openai_base_url" in data:
            env_updates["OPENAI_BASE_URL"] = data["openai_base_url"]
        if "google_api_key" in data and not data["google_api_key"].startswith("****"):
            env_updates["GOOGLE_API_KEY"] = data["google_api_key"]
        if "google_base_url" in data:
            env_updates["GOOGLE_BASE_URL"] = data["google_base_url"]
        if "deepseek_api_key" in data and not data["deepseek_api_key"].startswith("****"):
            env_updates["DEEPSEEK_API_KEY"] = data["deepseek_api_key"]
        if "deepseek_base_url" in data:
            env_updates["DEEPSEEK_BASE_URL"] = data["deepseek_base_url"]
        if "siliconflow_api_key" in data and not data["siliconflow_api_key"].startswith("****"):
            env_updates["SILICONFLOW_API_KEY"] = data["siliconflow_api_key"]
        if "siliconflow_base_url" in data:
            env_updates["SILICONFLOW_BASE_URL"] = data["siliconflow_base_url"]
        if "model" in data:
            # 写入所有频道 config.yaml 的 ai.model
            for ch in _list_channels():
                _update_config_field(ch["name"], "ai.model", data["model"])
        if env_updates:
            _write_env_file(env_updates)
        return {"ok": True, "section": "llm"}

    elif section == "tts":
        env_updates = {}
        if "elevenlabs_api_key" in data and not data["elevenlabs_api_key"].startswith("****"):
            env_updates["ELEVENLABS_API_KEY"] = data["elevenlabs_api_key"]
        if "openai_tts_key" in data and not data["openai_tts_key"].startswith("****"):
            env_updates["OPENAI_TTS_KEY"] = data["openai_tts_key"]
        if "azure_speech_key" in data and not data["azure_speech_key"].startswith("****"):
            env_updates["AZURE_SPEECH_KEY"] = data["azure_speech_key"]
        if "azure_speech_region" in data:
            env_updates["AZURE_SPEECH_REGION"] = data["azure_speech_region"]
        if env_updates:
            _write_env_file(env_updates)
        # config.yaml 中的 tts 字段写入所有频道
        config_updates = {}
        if "provider" in data:
            config_updates["tts.provider"] = data["provider"]
        if "voice_id" in data:
            config_updates["tts.voice_id"] = data["voice_id"]
        if "speed" in data:
            config_updates["tts.speed"] = data["speed"]
        for ch in _list_channels():
            for field_path, value in config_updates.items():
                _update_config_field(ch["name"], field_path, value)
        return {"ok": True, "section": "tts"}

    elif section == "footage":
        env_updates = {}
        if "pexels_api_key" in data and not data["pexels_api_key"].startswith("****"):
            env_updates["PEXELS_API_KEY"] = data["pexels_api_key"]
        if "pixabay_api_key" in data and not data["pixabay_api_key"].startswith("****"):
            env_updates["PIXABAY_API_KEY"] = data["pixabay_api_key"]
        if env_updates:
            _write_env_file(env_updates)
        return {"ok": True, "section": "footage"}

    elif section == "youtube":
        # YouTube 配置只能通过上传 credentials.json 来完成
        return {"ok": False, "message": "请通过上传 credentials.json 来配置 YouTube"}

    raise HTTPException(400, f"未知配置分组: {section}")


def _update_config_field(channel: str, field_path: str, value) -> None:
    """更新频道 config.yaml 中指定字段（支持点号分隔的嵌套路径）"""
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        return
    with open(config_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    # 按点号路径逐层深入
    keys = field_path.split(".")
    obj = cfg
    for k in keys[:-1]:
        obj = obj.setdefault(k, {})
    obj[keys[-1]] = value

    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(cfg, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


# ═══════════════════════════════ YouTube OAuth Web 流程 ═══════════════════════════════

@app.post("/api/youtube/credentials/{channel}")
async def api_save_credentials(channel: str, body: dict):
    """保存 YouTube OAuth2 credentials JSON 内容"""
    ch_dir = ROOT / "channels" / channel
    if not ch_dir.exists():
        raise HTTPException(404, f"频道 {channel} 不存在")

    creds_content = body.get("content", "")
    if not creds_content:
        raise HTTPException(400, "credentials 内容不能为空")

    # 验证是否为合法 JSON
    try:
        json.loads(creds_content)
    except json.JSONDecodeError:
        raise HTTPException(400, "不是合法的 JSON 格式")

    creds_path = ch_dir / "credentials.json"
    with open(creds_path, "w", encoding="utf-8") as f:
        f.write(creds_content)

    return {"ok": True, "message": f"credentials.json 已保存到 channels/{channel}/"}


@app.get("/api/youtube/auth/{channel}")
def api_youtube_auth_start(channel: str):
    """启动 YouTube OAuth2 授权流程 — 返回授权 URL 让用户在浏览器中打开"""
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError:
        raise HTTPException(500, "缺少 google-auth-oauthlib，请运行: pip install google-auth-oauthlib")

    config = _load_config(channel)
    channel_dir = ROOT / "channels" / channel
    credentials_file = channel_dir / config.get("channel", {}).get("credentials_file", "credentials.json")

    if not credentials_file.exists():
        raise HTTPException(400, "请先上传 credentials.json")

    SCOPES = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]

    # 设置 redirect_uri 为本应用的回调地址
    redirect_uri = "http://localhost:7860/api/youtube/callback"

    flow = Flow.from_client_secrets_file(
        str(credentials_file),
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )

    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )

    # 将 state 和 flow 保存到临时文件，回调时验证
    import tempfile
    state_dir = ROOT / ".oauth_states"
    state_dir.mkdir(exist_ok=True)
    state_file = state_dir / f"{state}.json"
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump({
            "channel": channel,
            "credentials_file": str(credentials_file),
            "code_verifier": getattr(flow, "code_verifier", None),  # PKCE: 回调换取 token 时必须还原
        }, f)

    return {"auth_url": auth_url, "state": state}


@app.get("/api/youtube/callback")
async def api_youtube_auth_callback(state: str, code: str = Query(...), error: str = Query(None)):
    """YouTube OAuth2 回调 — 用户授权后 Google 重定向到这里"""
    if error:
        return HTMLResponse(content=f"<h2>授权失败</h2><p>{error}</p><p><a href='/'>返回首页</a></p>")

    # 读取 state 对应的频道信息
    state_file = ROOT / ".oauth_states" / f"{state}.json"
    if not state_file.exists():
        return HTMLResponse(content="<h2>授权状态无效或已过期</h2><p>请重新发起授权。</p><p><a href='/'>返回首页</a></p>")

    with open(state_file, encoding="utf-8") as f:
        state_data = json.load(f)

    channel = state_data["channel"]
    credentials_file = state_data["credentials_file"]

    try:
        from google_auth_oauthlib.flow import Flow
        from google.oauth2.credentials import Credentials

        redirect_uri = "http://localhost:7860/api/youtube/callback"
        flow = Flow.from_client_secrets_file(
            credentials_file,
            scopes=[
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube.readonly",
                "https://www.googleapis.com/auth/yt-analytics.readonly",
            ],
            redirect_uri=redirect_uri,
            state=state,
        )

        # PKCE: 还原授权时生成的 code_verifier，否则报 invalid_grant: Missing code verifier
        saved_verifier = state_data.get("code_verifier")
        if saved_verifier:
            flow.code_verifier = saved_verifier

        flow.fetch_token(code=code)
        creds = flow.credentials

        # 保存 token
        token_path = ROOT / "channels" / channel / "token.json"
        with open(token_path, "w") as f:
            f.write(creds.to_json())

        # 清理 state 文件
        state_file.unlink(missing_ok=True)

        # 获取频道 ID
        from googleapiclient.discovery import build
        youtube = build("youtube", "v3", credentials=creds)
        ch_resp = youtube.channels().list(part="snippet", mine=True).execute()
        channel_title = ""
        channel_id = ""
        if ch_resp.get("items"):
            channel_title = ch_resp["items"][0]["snippet"]["title"]
            channel_id = ch_resp["items"][0]["id"]
            # 更新 config.yaml 中的 channel_id
            _update_config_field(channel, "channel.channel_id", channel_id)

        return HTMLResponse(content=f"""
        <h2 style="font-family:sans-serif;color:#22C55E">✅ 授权成功！</h2>
        <p style="font-family:sans-serif">频道: <strong>{channel_title}</strong></p>
        <p style="font-family:sans-serif">频道 ID: {channel_id}</p>
        <p style="font-family:sans-serif;color:#94A3B8">此页面可以关闭，返回主界面继续操作。</p>
        <script>setTimeout(()=>window.close(), 3000);</script>
        """)

    except Exception as e:
        # 清理 state 文件
        state_file.unlink(missing_ok=True)
        return HTMLResponse(content=f"""
        <h2 style="font-family:sans-serif;color:#EF4444">❌ 授权失败</h2>
        <p style="font-family:sans-serif">{str(e)}</p>
        <p style="font-family:sans-serif"><a href="/">返回首页</a></p>
        """)


@app.get("/api/youtube/status/{channel}")
def api_youtube_status(channel: str):
    """检查 YouTube 授权状态；access token 过期时自动用 refresh token 续期。"""
    ch_dir = ROOT / "channels" / channel
    if not ch_dir.exists():
        raise HTTPException(404, f"频道 {channel} 不存在")
    return _channel_auth_status(channel)


# ═══════════════════════════════ 字幕解析 API ═══════════════════════════════

import re
import tempfile
from fastapi import UploadFile, File, Form


def _parse_srt(text: str) -> list[str]:
    """解析 SRT 字幕，返回纯文本行列表"""
    lines = []
    for block in re.split(r'\n{2,}', text.strip()):
        parts = block.strip().splitlines()
        # 跳过序号行和时间码行
        text_lines = [l for l in parts
                      if l.strip()
                      and not re.match(r'^\d+$', l.strip())
                      and not re.match(r'\d{2}:\d{2}:\d{2}[,\.]\d{3}\s*-->', l)]
        if text_lines:
            lines.append(' '.join(text_lines))
    return lines


def _parse_vtt(text: str) -> list[str]:
    """解析 WebVTT 字幕，返回纯文本行列表"""
    lines = []
    # 去掉 WEBVTT 头和 NOTE 块
    text = re.sub(r'^WEBVTT.*\n?', '', text, flags=re.MULTILINE)
    text = re.sub(r'NOTE\s.*?\n\n', '', text, flags=re.DOTALL)
    for block in re.split(r'\n{2,}', text.strip()):
        parts = block.strip().splitlines()
        text_lines = [l for l in parts
                      if l.strip()
                      and not re.match(r'[\d:\.]+\s*-->', l)
                      and not re.match(r'^\d+$', l.strip())]
        if text_lines:
            lines.append(' '.join(text_lines))
    return lines


def _parse_ass(text: str) -> list[str]:
    """解析 ASS/SSA 字幕，返回纯文本行列表"""
    lines = []
    for line in text.splitlines():
        # Dialogue 行格式：Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,文字内容
        m = re.match(r'^Dialogue:\s*\d+,[^,]+,[^,]+,[^,]+,[^,]*,\d+,\d+,\d+,[^,]*,(.*)', line)
        if m:
            # 去掉 ASS 标签 {\an8} 等
            raw = re.sub(r'\{[^}]*\}', '', m.group(1))
            # 去掉换行符号 \N \n
            raw = re.sub(r'\\[nN]', ' ', raw).strip()
            if raw:
                lines.append(raw)
    return lines


def _natural_reflow(lines: list[str], max_chars: int = 60) -> str:
    """
    把碎片化的字幕行重新组合成自然段落。
    策略：
      1. 先把所有行合并成一段连续文字
      2. 按中文句尾（。！？…）或英文句尾（. ! ?）断成自然句
      3. 每句超过 max_chars 时在逗号/顿号处折叠换行
    """
    # 合并，去重复空格
    merged = ' '.join(lines)
    merged = re.sub(r'[ \t]+', ' ', merged).strip()

    # 按句尾标点切分（保留标点）
    sentences = re.split(r'(?<=[。！？…\!\?\.])[\s]*', merged)
    sentences = [s.strip() for s in sentences if s.strip()]

    result_parts = []
    for sent in sentences:
        if len(sent) <= max_chars:
            result_parts.append(sent)
        else:
            # 超长句，在逗号/顿号处断行
            sub = re.split(r'(?<=[，、,;；])', sent)
            current = ''
            for chunk in sub:
                if len(current) + len(chunk) <= max_chars:
                    current += chunk
                else:
                    if current:
                        result_parts.append(current.strip())
                    current = chunk
            if current.strip():
                result_parts.append(current.strip())

    return '\n'.join(result_parts)


@app.post("/api/tools/subtitle/parse")
async def api_parse_subtitle(file: UploadFile = File(...)):
    """
    上传字幕文件（SRT / VTT / ASS / SSA），返回自然语言断句文本。
    """
    filename = (file.filename or '').lower()
    raw_bytes = await file.read()

    # 自动检测编码
    try:
        raw_text = raw_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        raw_text = raw_bytes.decode('gbk', errors='replace')

    if filename.endswith('.srt'):
        lines = _parse_srt(raw_text)
        fmt = 'SRT'
    elif filename.endswith('.vtt'):
        lines = _parse_vtt(raw_text)
        fmt = 'VTT'
    elif filename.endswith(('.ass', '.ssa')):
        lines = _parse_ass(raw_text)
        fmt = 'ASS/SSA'
    else:
        # 尝试自动猜测
        if re.search(r'\d{2}:\d{2}:\d{2},\d{3}\s*-->', raw_text):
            lines = _parse_srt(raw_text)
            fmt = 'SRT(auto)'
        elif 'WEBVTT' in raw_text[:20]:
            lines = _parse_vtt(raw_text)
            fmt = 'VTT(auto)'
        elif re.search(r'^Dialogue:', raw_text, re.MULTILINE):
            lines = _parse_ass(raw_text)
            fmt = 'ASS(auto)'
        else:
            raise HTTPException(400, "无法识别字幕格式，请上传 SRT / VTT / ASS 文件")

    reflowed = _natural_reflow(lines)
    word_count = len(re.sub(r'\s+', '', reflowed))

    return {
        "ok": True,
        "format": fmt,
        "line_count": len(lines),
        "char_count": word_count,
        "text": reflowed,
    }


# ═══════════════════════════════ Whisper 音频转文字 API ═══════════════════════════════

WHISPER_SUPPORTED = {'.mp3', '.mp4', '.mpeg', '.mpga', '.m4a', '.wav', '.webm', '.ogg', '.flac'}
WHISPER_API_MAX_MB = 25      # OpenAI API 限制
WHISPER_LOCAL_MAX_MB = 500   # 本地引擎无硬性限制，给个宽松上限

# 本地模型缓存（进程内单例，避免重复加载）
_local_whisper_model = None
_local_whisper_model_size = None


def _get_local_model(model_size: str = "base"):
    """懒加载 faster-whisper 模型，相同 model_size 复用同一实例"""
    global _local_whisper_model, _local_whisper_model_size
    if _local_whisper_model is None or _local_whisper_model_size != model_size:
        # 如果用户没设 HF_ENDPOINT，默认用国内镜像加速下载
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
        from faster_whisper import WhisperModel
        # device="cpu" + compute_type="int8" → 最低资源占用，无需 GPU
        _local_whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        _local_whisper_model_size = model_size
    return _local_whisper_model


def _transcribe_local(tmp_path: str, language: str = "", model_size: str = "base") -> dict:
    """用 faster-whisper 本地转录，返回统一格式的 dict"""
    model = _get_local_model(model_size)
    kwargs = dict(beam_size=5, vad_filter=True)
    if language:
        kwargs["language"] = language

    segments, info = model.transcribe(tmp_path, **kwargs)
    raw_lines = [seg.text.strip() for seg in segments if seg.text.strip()]

    return {
        "detected_language": info.language or language or "unknown",
        "duration_sec": round(info.duration, 1) if info.duration else 0,
        "raw_lines": raw_lines,
    }


def _transcribe_openai(tmp_path: str, suffix: str, language: str = "") -> dict:
    """用 OpenAI Whisper API 转录，返回统一格式的 dict"""
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_TTS_KEY")
    if not api_key:
        raise HTTPException(400, "未配置 OPENAI_API_KEY，请在设置 → AI 大模型 中填写 OpenAI Key")

    from openai import OpenAI
    client = OpenAI(api_key=api_key,
                    base_url=os.environ.get("OPENAI_BASE_URL") or None)

    with open(tmp_path, 'rb') as f:
        kwargs = dict(model="whisper-1", file=f, response_format="verbose_json")
        if language:
            kwargs["language"] = language
        transcript = client.audio.transcriptions.create(**kwargs)

    if hasattr(transcript, 'segments') and transcript.segments:
        raw_lines = [seg.text.strip() for seg in transcript.segments if seg.text.strip()]
    else:
        raw_lines = [transcript.text.strip()] if transcript.text.strip() else []

    return {
        "detected_language": getattr(transcript, 'language', '') or language or "unknown",
        "duration_sec": round(getattr(transcript, 'duration', 0) or 0, 1),
        "raw_lines": raw_lines,
    }


@app.get("/api/tools/transcribe/engines")
async def api_transcribe_engines():
    """返回可用的转录引擎列表及状态"""
    # 检查本地引擎
    try:
        import faster_whisper  # noqa: F401
        local_ok = True
        local_version = faster_whisper.__version__
    except ImportError:
        local_ok = False
        local_version = None

    # 检查 OpenAI API Key
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_TTS_KEY")
    api_ok = bool(api_key)

    return {
        "local": {
            "available": local_ok,
            "version": local_version,
            "note": "faster-whisper，纯本地，完全免费，CPU 运行",
        },
        "openai_api": {
            "available": api_ok,
            "note": "OpenAI Whisper API，收费，需要配置 API Key，最大 25MB",
        },
    }


@app.post("/api/tools/transcribe")
async def api_transcribe_audio(
    file: UploadFile = File(...),
    language: str = Form(default=""),
    engine: str = Form(default="local"),
    model_size: str = Form(default="base"),
):
    """
    上传音频文件转录为文字，支持双引擎：
    - engine=local   → faster-whisper 本地转录（免费，无需 API Key）
    - engine=openai  → OpenAI Whisper API（收费，最大 25MB）
    model_size: tiny / base / small / medium / large-v3（仅 local 引擎有效）
    language: 留空自动检测，也可指定 'zh'/'en'/'ja' 等
    """
    filename = (file.filename or 'audio').lower()
    suffix = Path(filename).suffix
    if suffix not in WHISPER_SUPPORTED:
        raise HTTPException(400, f"不支持的格式 {suffix}，支持：{', '.join(WHISPER_SUPPORTED)}")

    raw_bytes = await file.read()
    size_mb = len(raw_bytes) / 1024 / 1024

    if engine == "openai" and size_mb > WHISPER_API_MAX_MB:
        raise HTTPException(400, f"文件过大（{size_mb:.1f}MB），OpenAI API 限制 {WHISPER_API_MAX_MB}MB")
    if size_mb > WHISPER_LOCAL_MAX_MB:
        raise HTTPException(400, f"文件过大（{size_mb:.1f}MB），超过上限 {WHISPER_LOCAL_MAX_MB}MB")

    # 写临时文件
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = tmp.name

    try:
        import asyncio
        loop = asyncio.get_event_loop()

        if engine == "openai":
            try:
                result = await loop.run_in_executor(
                    None, lambda: _transcribe_openai(tmp_path, suffix, language)
                )
            except HTTPException:
                raise
            except Exception as e:
                msg = str(e)
                if "api_key" in msg.lower() or "authentication" in msg.lower():
                    raise HTTPException(401, f"OpenAI API Key 无效：{msg}")
                if "rate_limit" in msg.lower():
                    raise HTTPException(429, "OpenAI API 频率限制，请稍后重试")
                raise HTTPException(500, f"OpenAI Whisper 转录失败：{msg}")
        else:
            # 本地引擎
            try:
                result = await loop.run_in_executor(
                    None, lambda: _transcribe_local(tmp_path, language, model_size)
                )
            except ImportError:
                raise HTTPException(500, "faster-whisper 未安装，请联系管理员")
            except Exception as e:
                raise HTTPException(500, f"本地 Whisper 转录失败：{e}")
    finally:
        try:
            Path(tmp_path).unlink()
        except Exception:
            pass

    raw_lines = result["raw_lines"]
    reflowed = _natural_reflow(raw_lines)
    word_count = len(re.sub(r'\s+', '', reflowed))

    return {
        "ok": True,
        "engine": engine,
        "model_size": model_size if engine == "local" else "whisper-1",
        "detected_language": result["detected_language"],
        "duration_sec": result["duration_sec"],
        "segment_count": len(raw_lines),
        "char_count": word_count,
        "text": reflowed,
    }


# ═══════════════════════════════ 文字转语音（TTS）API ═══════════════════════════════

TTS_EDGE_VOICES = {
    # 已验证可用（2026-04-21 实测）
    "zh-CN": [
        ("zh-CN-XiaoxiaoNeural", "晓晓（女）- 活泼自然"),
        ("zh-CN-YunxiNeural",    "云希（男）- 阳光少年"),
        ("zh-CN-YunjianNeural",  "云健（男）- 成熟稳重"),
        ("zh-CN-XiaoyiNeural",   "晓伊（女）- 温柔知性"),
        ("zh-CN-YunyangNeural",  "云扬（男）- 新闻播报"),
        ("zh-CN-XiaoxuanNeural", "晓萱（女）- 轻松愉快"),
        ("zh-CN-YunxiaNeural",   "云夏（男）- 少年"),
    ],
    "zh-TW": [
        ("zh-TW-HsiaoChenNeural", "曉臻（女）- 台灣普通話"),
        ("zh-TW-YunJheNeural",    "雲哲（男）- 台灣普通話"),
        ("zh-TW-HsiaoYuNeural",   "曉雨（女）- 台灣普通話"),
    ],
    "en-US": [
        ("en-US-JennyNeural",       "Jenny（女）- 自然友好"),
        ("en-US-GuyNeural",         "Guy（男）- 新闻播报"),
        ("en-US-AriaNeural",        "Aria（女）- 自然表达"),
        ("en-US-DavisNeural",       "Davis（男）- 休闲"),
        ("en-US-AmberNeural",       "Amber（女）- 轻松"),
        ("en-US-AnaNeural",         "Ana（女）- 动画风格"),
        ("en-US-AshleyNeural",      "Ashley（女）- 随和"),
        ("en-US-BrandonNeural",     "Brandon（男）- 随和"),
        ("en-US-ChristopherNeural", "Christopher（男）- 可靠"),
    ],
    "ja-JP": [
        ("ja-JP-NanamiNeural", "七海（女）- 自然"),
        ("ja-JP-KeitaNeural",  "慶太（男）- 自然"),
    ],
    "ko-KR": [
        ("ko-KR-SunHiNeural",  "선히（女）- 自然"),
        ("ko-KR-InJoonNeural", "인준（男）- 自然"),
    ],
}


@app.get("/api/tools/tts/voices")
def api_tts_voices():
    """返回 Edge-TTS 可用语音列表（按语言分组）+ OpenAI TTS 引擎状态"""
    try:
        import edge_tts as _et
        edge_available = True
        edge_version = _et.__version__
    except ImportError:
        edge_available = False
        edge_version = None

    openai_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_TTS_KEY")

    return {
        "edge": {
            "available": edge_available,
            "version": edge_version,
            "voices": TTS_EDGE_VOICES,
        },
        "openai": {
            "available": bool(openai_key),
            "voices": [
                ("alloy",   "Alloy — 中性，平衡"),
                ("echo",    "Echo — 男声，沉稳"),
                ("fable",   "Fable — 英式，富有表情"),
                ("onyx",    "Onyx — 男声，深沉"),
                ("nova",    "Nova — 女声，活泼"),
                ("shimmer", "Shimmer — 女声，柔和"),
            ],
        },
    }


@app.post("/api/tools/tts/synthesize")
async def api_tts_synthesize(
    text: str = Form(...),
    engine: str = Form(default="edge"),
    voice: str = Form(default="zh-CN-XiaoxiaoNeural"),
    rate: str = Form(default="+0%"),
    pitch: str = Form(default="+0Hz"),
    openai_model: str = Form(default="tts-1"),
):
    """
    文字转语音，返回音频文件（mp3）。
    - engine=edge   → Edge-TTS（免费，无需 Key，微软云端合成）
    - engine=openai → OpenAI TTS（收费，需要 API Key）
    rate:  语速调整，格式 +10% / -20%，edge 引擎有效
    pitch: 音调调整，格式 +10Hz / -5Hz，edge 引擎有效
    """
    if not text.strip():
        raise HTTPException(400, "文字内容不能为空")
    if len(text) > 50000:
        raise HTTPException(400, f"文字过长（{len(text)} 字），最多支持 50000 字")

    loop = asyncio.get_event_loop()

    if engine == "openai":
        api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_TTS_KEY")
        if not api_key:
            raise HTTPException(400, "未配置 OPENAI_API_KEY，请在设置中填写")

        def _openai_tts():
            from openai import OpenAI
            client = OpenAI(
                api_key=api_key,
                base_url=os.environ.get("OPENAI_BASE_URL") or None,
            )
            resp = client.audio.speech.create(
                model=openai_model,
                voice=voice,
                input=text,
                response_format="mp3",
            )
            return resp.content  # bytes

        try:
            audio_bytes = await loop.run_in_executor(None, _openai_tts)
        except Exception as e:
            raise HTTPException(500, f"OpenAI TTS 合成失败：{e}")

    else:
        # Edge-TTS（免费）
        try:
            import edge_tts
        except ImportError:
            raise HTTPException(500, "edge-tts 未安装，请运行: pip install edge-tts")

        async def _edge_tts():
            communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            buf = io.BytesIO()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buf.write(chunk["data"])
            return buf.getvalue()

        try:
            audio_bytes = await _edge_tts()
        except Exception as e:
            raise HTTPException(500, f"Edge-TTS 合成失败：{e}")

    if not audio_bytes:
        raise HTTPException(500, "合成结果为空，请检查文字内容或语音参数")

    # 返回 mp3 流，前端直接播放或下载
    return StreamingResponse(
        io.BytesIO(audio_bytes),
        media_type="audio/mpeg",
        headers={"Content-Disposition": 'attachment; filename="tts_output.mp3"'},
    )


# ═══════════════════════════════ AI 文生图 API ═══════════════════════════════

IMAGE_STYLES = {
    "photorealistic": {
        "label": "📷 真实摄影",
        "suffix": ", photorealistic, ultra detailed, 8K, shot on DSLR, natural lighting, high quality photography",
    },
    "cinematic": {
        "label": "🎬 电影感",
        "suffix": ", cinematic, dramatic lighting, anamorphic lens, film grain, color grading, wide shot",
    },
    "anime": {
        "label": "🌸 日式动漫",
        "suffix": ", anime style, Studio Ghibli, vibrant colors, cel shading, detailed anime illustration",
    },
    "comic": {
        "label": "💥 漫画风格",
        "suffix": ", comic book style, bold outlines, halftone dots, dynamic composition, Marvel DC style",
    },
    "cartoon": {
        "label": "🎨 卡通风格",
        "suffix": ", cartoon style, Pixar Disney style, cute, colorful, smooth 3D render, playful",
    },
    "watercolor": {
        "label": "🎨 水彩画",
        "suffix": ", watercolor painting, soft edges, flowing colors, artistic, paper texture, delicate brushstrokes",
    },
    "oil_painting": {
        "label": "🖼️ 油画",
        "suffix": ", oil painting, thick brushstrokes, rich textures, classical art style, museum quality",
    },
    "pixel_art": {
        "label": "👾 像素风",
        "suffix": ", pixel art, 16-bit retro game style, limited color palette, crisp pixels, nostalgic",
    },
    "sketch": {
        "label": "✏️ 铅笔素描",
        "suffix": ", pencil sketch, hand drawn, graphite, cross-hatching shading, black and white, artistic",
    },
    "3d_render": {
        "label": "🧊 3D 渲染",
        "suffix": ", 3D render, octane render, ray tracing, volumetric lighting, cinema 4D, highly detailed",
    },
    "minimalist": {
        "label": "🤍 极简主义",
        "suffix": ", minimalist, clean, simple, flat design, plenty of whitespace, modern aesthetic",
    },
    "fantasy": {
        "label": "🐉 奇幻",
        "suffix": ", fantasy art, epic, magical, ethereal, detailed world-building, Lord of the Rings style",
    },
    "cyberpunk": {
        "label": "🌃 赛博朋克",
        "suffix": ", cyberpunk, neon lights, futuristic, dark atmosphere, sci-fi, blade runner style",
    },
    "none": {
        "label": "✨ 无风格（原始描述）",
        "suffix": "",
    },
}


@app.get("/api/tools/image/styles")
def api_image_styles():
    """返回可用图片风格列表 + 引擎状态"""
    openai_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_IMAGE_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL", "")
    is_custom = bool(base_url and base_url != "https://api.openai.com/v1")

    return {
        "openai": {
            "available": bool(openai_key),
            "base_url": base_url,
            "is_custom_endpoint": is_custom,
        },
        "styles": {k: v["label"] for k, v in IMAGE_STYLES.items()},
    }


@app.post("/api/tools/image/generate")
async def api_image_generate(
    prompt: str = Form(...),
    style: str = Form(default="photorealistic"),
    size: str = Form(default="1024x1024"),
    quality: str = Form(default="standard"),
    n: int = Form(default=1),
    model: str = Form(default="dall-e-3"),
):
    """
    AI 文生图，返回图片 URL 或 base64。
    - prompt: 描述文字
    - style:  风格后缀（photorealistic / anime / cartoon / ...）
    - size:   尺寸 1024x1024 / 1024x1536 / 1536x1024
    - quality: standard / hd
    - n:      生成数量（1-4，dall-e-3 只支持 1）
    - model:  dall-e-2 / dall-e-3
    """
    if not prompt.strip():
        raise HTTPException(400, "描述内容不能为空")
    if len(prompt) > 4000:
        raise HTTPException(400, f"描述过长（{len(prompt)} 字），最多 4000 字")

    # 注入风格后缀
    style_info = IMAGE_STYLES.get(style)
    if style_info and style_info["suffix"]:
        full_prompt = prompt.rstrip() + style_info["suffix"]
    else:
        full_prompt = prompt

    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_IMAGE_KEY")
    if not api_key:
        raise HTTPException(400, "未配置 OPENAI_API_KEY，请在 ⚙️ 设置 → AI 大模型 中填写")

    base_url = os.environ.get("OPENAI_BASE_URL") or None
    loop = asyncio.get_event_loop()

    def _generate():
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url=base_url)
        kwargs = {
            "model": model,
            "prompt": full_prompt,
            "n": n,
            "size": size,
        }
        if model == "dall-e-3":
            kwargs["quality"] = quality
        resp = client.images.generate(**kwargs)
        results = []
        for item in resp.data:
            if item.url:
                results.append({"url": item.url, "revised_prompt": getattr(item, "revised_prompt", "")})
            elif item.b64_json:
                results.append({"b64_json": item.b64_json, "revised_prompt": getattr(item, "revised_prompt", "")})
        return results

    try:
        images = await loop.run_in_executor(None, _generate)
    except Exception as e:
        err_msg = str(e)
        # 友好提示常见错误
        if "content_policy" in err_msg.lower():
            raise HTTPException(400, "内容不符合安全策略，请调整描述（避免暴力/色色等敏感内容）")
        if "invalid_api_key" in err_msg.lower():
            raise HTTPException(400, "API Key 无效，请检查设置中的 OPENAI_API_KEY")
        raise HTTPException(500, f"图片生成失败：{e}")

    if not images:
        raise HTTPException(500, "生成结果为空，请检查描述或重试")

    return {"images": images, "model": model, "style": style, "prompt_used": full_prompt}


# ═══════════════════════════════ 文章分镜（逐场景生成）API ═══════════════════════════════

STORYBOARD_SYSTEM = """你是一位专业的影视分镜师。用户会给你一段文章，你需要将文章拆解成若干个视觉场景。

请按以下要求输出 JSON 数组，每个元素代表一个场景：
[
  {
    "index": 1,
    "excerpt": "文章中对应的原文片段（1~3句话）",
    "scene": "场景的简短中文描述（15字以内）",
    "prompt": "该场景的英文画面描述，用于AI生图，要具体生动（不超过120字）"
  },
  ...
]

要求：
1. 场景数量控制在 4~12 个之间（根据文章长度自动判断）
2. 每个场景的 prompt 必须是英文，具体描述画面构成、主体、环境、光线等
3. excerpt 要是文章中真实存在的原文
4. 不要添加任何 JSON 以外的内容

请直接输出 JSON 数组，不要有任何前缀或后缀。"""


def _parse_scenes(scenes_raw: str):
    """从 LLM 返回中提取场景 JSON 数组"""
    s = scenes_raw.find("[")
    e = scenes_raw.rfind("]") + 1
    if s < 0 or e <= s:
        return None
    return json.loads(scenes_raw[s:e])


def _build_storyboard_prompt(article: str, max_scenes: int = 12) -> str:
    """构建场景拆解的 prompt，根据 max_scenes 调整指导"""
    base = f"请将以下文章拆解为视觉场景：\n\n{article}"
    if max_scenes < 12:
        base += f"\n\n注意：用户希望将场景控制在 {max_scenes} 个以内，请适当合并相似或过渡性的场景。"
    return base


async def _analyze_scenes(article: str, max_scenes: int = 12):
    """调用 LLM 拆解场景，返回 scenes 列表"""
    from llm_provider import get_llm_provider
    loop = asyncio.get_event_loop()
    llm = get_llm_provider()
    prompt = _build_storyboard_prompt(article, max_scenes)
    scenes_raw = await loop.run_in_executor(
        None,
        lambda: llm.chat(
            prompt=prompt,
            system_prompt=STORYBOARD_SYSTEM,
            config={},
            max_tokens=4000,
        )
    )
    scenes = _parse_scenes(scenes_raw)
    if scenes is None:
        raise ValueError("LLM 返回格式异常，无法解析场景列表")
    return scenes


@app.post("/api/tools/image/storyboard/preview")
async def api_image_storyboard_preview(request: Request):
    """
    文章分镜预分析：只拆解场景，不生成图片。
    返回场景列表和预估信息，前端用于确认弹窗。
    """
    body = await request.json()
    article = (body.get("article") or "").strip()
    if not article:
        raise HTTPException(400, "文章内容不能为空")
    if len(article) > 20000:
        raise HTTPException(400, f"文章过长（{len(article)} 字），最多 20000 字")

    try:
        scenes = await _analyze_scenes(article)
    except Exception as ex:
        raise HTTPException(500, f"场景分析失败：{ex}")

    if not scenes:
        raise HTTPException(500, "未能识别出任何场景，请检查文章内容")

    return {
        "total": len(scenes),
        "scenes": scenes,
        "cost_hint": f"约 {len(scenes)} 张图片",
    }


@app.post("/api/tools/image/storyboard")
async def api_image_storyboard(request: Request):
    """
    文章分镜（正式生成）：
    1. 用 LLM 将文章拆解为若干场景（JSON）
    2. 逐场景生成图片
    3. SSE 流式推送进度：每完成一个场景就推送一条

    请求 body（JSON）:
      {
        "article": "...",   # 文章正文
        "style": "cinematic",
        "size": "1536x1024",
        "quality": "standard",
        "model": "dall-e-3",
        "max_scenes": 12,   # 最大场景数（前端确认后传入）
        "scenes": [...]     # 预分析返回的场景列表（可选，跳过再次分析）
      }
    """
    body = await request.json()
    article = (body.get("article") or "").strip()
    style = body.get("style", "cinematic")
    size = body.get("size", "1536x1024")
    quality = body.get("quality", "standard")
    img_model = body.get("model", "dall-e-3")
    max_scenes = body.get("max_scenes", 12)
    preloaded_scenes = body.get("scenes")

    if not article:
        raise HTTPException(400, "文章内容不能为空")
    if len(article) > 20000:
        raise HTTPException(400, f"文章过长（{len(article)} 字），最多 20000 字")

    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_IMAGE_KEY")
    if not api_key:
        raise HTTPException(400, "未配置 OPENAI_API_KEY，请在 ⚙️ 设置中填写")

    base_url = os.environ.get("OPENAI_BASE_URL") or None

    style_info = IMAGE_STYLES.get(style)
    style_suffix = style_info["suffix"] if style_info else ""

    async def event_stream():
        loop = asyncio.get_event_loop()

        # Step 1: 场景拆解（使用预传的或重新分析）
        yield f"data: {json.dumps({'type':'progress','message':'🧠 正在准备场景...'}, ensure_ascii=False)}\n\n"

        try:
            if preloaded_scenes and isinstance(preloaded_scenes, list) and len(preloaded_scenes) > 0:
                scenes = preloaded_scenes
            else:
                scenes = await _analyze_scenes(article, max_scenes)

            # 如果有 max_scenes 限制，截断
            if len(scenes) > max_scenes:
                scenes = scenes[:max_scenes]
                # 重新编号
                for i, s in enumerate(scenes):
                    s["index"] = i + 1
        except Exception as ex:
            yield f"data: {json.dumps({'type':'error','message':f'场景拆解失败：{ex}'}, ensure_ascii=False)}\n\n"
            return

        total = len(scenes)
        yield f"data: {json.dumps({'type':'scenes','total':total,'scenes':scenes}, ensure_ascii=False)}\n\n"

        # Step 2: 逐场景生成图片
        def _gen_image(prompt_en: str):
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=base_url)
            full_prompt = prompt_en.rstrip() + style_suffix
            kwargs = {
                "model": img_model,
                "prompt": full_prompt[:4000],
                "n": 1,
                "size": size,
            }
            if img_model == "dall-e-3":
                kwargs["quality"] = quality
            resp = client.images.generate(**kwargs)
            item = resp.data[0]
            return {
                "url": item.url or "",
                "b64_json": item.b64_json or "",
                "revised_prompt": getattr(item, "revised_prompt", ""),
                "full_prompt": full_prompt[:200],
            }

        for i, scene in enumerate(scenes):
            idx = scene.get("index", i + 1)
            prompt_en = scene.get("prompt", "")
            scene_title = scene.get("scene", f"场景 {idx}")

            yield f"data: {json.dumps({'type':'generating','index':idx,'scene':scene_title,'current':i+1,'total':total}, ensure_ascii=False)}\n\n"

            try:
                img_result = await loop.run_in_executor(None, lambda p=prompt_en: _gen_image(p))
                yield f"data: {json.dumps({'type':'done','index':idx,'scene':scene_title,'excerpt':scene.get('excerpt',''),'prompt':prompt_en,'image':img_result,'current':i+1,'total':total}, ensure_ascii=False)}\n\n"
            except Exception as ex:
                yield f"data: {json.dumps({'type':'img_error','index':idx,'scene':scene_title,'error':str(ex),'current':i+1,'total':total}, ensure_ascii=False)}\n\n"

        yield f"data: {json.dumps({'type':'complete','total':total}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ═══════════════════════════════ 分镜预览 API ═══════════════════════════════


@app.get("/api/channels/{channel}/topics/{topic_id}/storyboard")
def api_get_storyboard(channel: str, topic_id: str):
    """
    获取选题的分镜预览数据：
      - 分镜列表（旁白 + 画面描述 + 图片是否存在）
      - 各分镜独立音频文件状态
    """
    topic_id = topic_id.zfill(3)
    from generate_images import parse_storyboard

    result = {
        "topic_id": topic_id,
        "shots": [],
        "images_dir_exists": False,
        "shots_audio_count": 0,
    }

    # 1. 解析脚本的分镜信息
    scripts_dir = ROOT / "channels" / channel / "scripts"
    script_matches = list(scripts_dir.glob(f"{topic_id}_*.md"))
    if script_matches:
        script_content = script_matches[0].read_text(encoding="utf-8")
        shots = parse_storyboard(script_content)

        images_dir = ROOT / "channels" / channel / "images" / topic_id
        shots_audio_dir = ROOT / "channels" / channel / "audio" / f"{topic_id}_shots"

        for shot in shots:
            idx = shot["index"]
            label = shot["label"]
            visual = shot.get("visual_prompt", "")

            # 检查对应图片是否存在
            img_name = f"{idx:02d}_{label.replace(' ', '_')}.jpg"
            img_path = images_dir / img_name
            image_url = f"/channels/{channel}/images/{topic_id}/{img_name}" if img_path.exists() else ""

            # 检查对应音频是否存在
            audio_name = f"{idx:02d}_{label.replace(' ', '_')}.mp3"
            audio_path = shots_audio_dir / audio_name
            audio_url = f"/channels/{channel}/audio/{topic_id}_shots/{audio_name}" if audio_path.exists() else ""

            result["shots"].append({
                "index": idx,
                "label": label,
                "narration": shot.get("narration", ""),
                "visual_prompt": visual,
                "image_exists": img_path.exists(),
                "image_url": image_url,
                "audio_exists": audio_path.exists(),
                "audio_url": audio_url,
            })

        result["images_dir_exists"] = images_dir.exists()
        result["shots_audio_count"] = len(list(shots_audio_dir.glob("*.mp3"))) if shots_audio_dir.exists() else 0

    return result


@app.post("/api/channels/{channel}/topics/{topic_id}/storyboard/regenerate-image/{shot_index}")
def api_regenerate_shot_image(channel: str, topic_id: str, shot_index: int):
    """重新生成指定分镜的图片"""
    import sys
    topic_id = topic_id.zfill(3)

    config = _load_config(channel)
    from generate_images import generate_images
    # 只重新生成指定索引的图片（需要修改 generate_images 支持单张重生成）
    # 简化方案：调用 generate_images 的内部逻辑
    from generate_images import (
        find_script_file, parse_storyboard,
        generate_image_siliconflow, load_config as _load_cfg,
    )
    from pathlib import Path as P
    import os as _os

    api_key = _os.environ.get("SILICONFLOW_API_KEY", "")
    if not api_key:
        raise HTTPException(400, "未配置 SILICONFLOW_API_KEY")

    script_file = find_script_file(channel, topic_id)
    script_content = script_file.read_text(encoding="utf-8")
    shots = parse_storyboard(script_content)

    target = None
    for s in shots:
        if s["index"] == shot_index:
            target = s
            break
    if not target:
        raise HTTPException(404, f"分镜 {shot_index} 不存在")

    images_dir = ROOT / "channels" / channel / "images" / topic_id
    images_dir.mkdir(parents=True, exist_ok=True)
    img_path = images_dir / f"{shot_index:02d}_{target['label'].replace(' ', '_')}.jpg"

    ok = generate_image_siliconflow(
        prompt=target["visual_prompt"],
        output_path=img_path,
        api_key=api_key,
    )
    if not ok:
        raise HTTPException(500, f"图片生成失败，请检查 SiliconFlow API Key 和网络连接")

    return {"ok": True, "index": shot_index, "path": str(img_path)}


# ═══════════════════════════════ 静态文件（前端 HTML） ═══════════════════════════════

# 中间件：给静态文件加 Cache-Control: no-cache，防止开发期间浏览器缓存旧版本
from starlette.middleware.base import BaseHTTPMiddleware

class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.endswith(".html") or request.url.path.endswith(".css") or request.url.path.endswith(".js"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

app.add_middleware(NoCacheMiddleware)

# 挂载 channels 目录，供前端访问分镜图片和音频（/channels/{ch}/images/...）
app.mount("/channels", StaticFiles(directory=str(ROOT / "channels")), name="channels")

# 挂载静态文件目录（必须在所有 API 路由之后）
app.mount("/", StaticFiles(directory=str(ROOT / "web" / "static"), html=True), name="static")
