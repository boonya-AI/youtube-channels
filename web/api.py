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
import traceback
from pathlib import Path
from typing import Optional

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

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
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    if not topics_path.exists():
        return []
    with open(topics_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("topics") or []


def _save_topics(channel: str, topics: list[dict]) -> None:
    topics_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
    topics_path.parent.mkdir(parents=True, exist_ok=True)
    with open(topics_path, "w", encoding="utf-8") as f:
        yaml.dump({"topics": topics}, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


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

class PipelineFullRequest(BaseModel):
    channel: str
    topic_id: str = ""
    schedule: bool = False


# ═══════════════════════════════ REST API ═══════════════════════════════

@app.get("/api/channels")
def api_list_channels():
    """列出所有频道"""
    return _list_channels()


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
    topic_id = topic_id.zfill(3)
    topics = _load_topics(channel)
    found = False
    for t in topics:
        if t.get("id") == topic_id:
            t["status"] = body.status
            found = True
            break
    if not found:
        raise HTTPException(404, f"选题 {topic_id} 不存在")
    _save_topics(channel, topics)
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


def _run_step_sync(channel: str, step: str, topic_id: str, schedule: bool):
    """同步执行单个 pipeline 步骤，yield SSE 事件"""
    config = _load_config(channel)

    try:
        if step == "topics":
            yield _sse_event("log", {"text": f"🔍 检查选题库..."})
            from generate_topics import generate_topics, save_topics

            pending = [t for t in _load_topics(channel) if t.get("status") == "pending"]
            if len(pending) >= 5:
                yield _sse_event("log", {"text": f"✅ 已有 {len(pending)} 个 pending 选题，无需补充"})
                best = max(pending, key=lambda t: t.get("estimated_virality", 0))
                yield _sse_event("log", {"text": f"📌 推荐选题: {best['id']} — {best.get('topic', '')} (潜力:{best.get('estimated_virality', '?')})"})
            else:
                yield _sse_event("log", {"text": f"⚠️ pending 选题不足（{len(pending)} 个），开始生成..."})
                count = config.get("ai", {}).get("topics_per_batch", 30)
                new_topics = generate_topics(channel, count)
                save_topics(channel, new_topics)
                yield _sse_event("log", {"text": f"✅ 已生成并保存 {len(new_topics)} 个选题"})

        elif step == "script":
            if not topic_id:
                yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
                return
            from generate_script import load_topic, generate_script, save_script, update_topic_status

            topic = load_topic(channel, topic_id)
            yield _sse_event("log", {"text": f"📝 正在生成脚本：{topic.get('topic', '')}"})
            script = generate_script(channel, topic, config)
            script_path = save_script(channel, topic, script)
            update_topic_status(channel, topic_id, "scripting")
            yield _sse_event("log", {"text": f"✅ 脚本已保存: {script_path}"})

        elif step == "audio":
            if not topic_id:
                yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
                return
            from synthesize_audio import synthesize_audio

            yield _sse_event("log", {"text": f"🎙️ 开始 TTS 配音合成..."})
            audio_path = synthesize_audio(channel, topic_id, config)
            yield _sse_event("log", {"text": f"✅ 配音合成完成: {audio_path}"})

        elif step == "video":
            if not topic_id:
                yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
                return
            from compose_video import run_compose

            yield _sse_event("log", {"text": f"🎬 开始视频合成..."})
            video_path = run_compose(channel, topic_id, config)
            yield _sse_event("log", {"text": f"✅ 视频合成完成: {video_path}"})

        elif step == "upload":
            if not topic_id:
                yield _sse_event("error", {"type": "param", "message": "请先指定选题 ID"})
                return
            from upload import run_upload

            yield _sse_event("log", {"text": f"⬆️ 开始上传到 YouTube..."})
            video_id = run_upload(channel, topic_id, config, schedule=schedule)
            yield _sse_event("log", {"text": f"✅ 上传完成，Video ID: {video_id}"})

        elif step == "analytics":
            from analytics import run_daily_report

            yield _sse_event("log", {"text": f"📊 开始数据追踪..."})
            stats = run_daily_report(channel, config)
            yield _sse_event("log", {"text": f"✅ 数据追踪完成，共 {len(stats)} 个视频"})

        else:
            yield _sse_event("error", {"type": "param", "message": f"未知步骤: {step}"})
            return

        yield _sse_event("done", {"step": step, "success": True})

    except SystemExit:
        # pipeline 里的 sys.exit() 不应该杀掉 web 服务
        yield _sse_event("error", {"type": "pipeline", "message": f"步骤 {step} 执行中断（pipeline 调用了 sys.exit）"})
    except Exception as e:
        err_type, err_msg = _classify_error(e)
        yield _sse_event("log", {"text": f"❌ {err_msg}"})
        yield _sse_event("log", {"text": traceback.format_exc()[-500:]})
        yield _sse_event("error", {"type": err_type, "message": err_msg})


@app.post("/api/pipeline/step")
async def api_run_step(body: PipelineStepRequest):
    """执行单个 pipeline 步骤（SSE 流式返回日志）"""

    async def event_stream():
        loop = asyncio.get_event_loop()
        # 用 run_in_executor 在线程中跑同步 pipeline，同时 yield SSE
        queue: asyncio.Queue = asyncio.Queue()

        def sync_worker():
            for chunk in _run_step_sync(body.channel, body.step, body.topic_id, body.schedule):
                loop.call_soon_threadsafe(queue.put_nowait, chunk)
            loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

        await loop.run_in_executor(None, sync_worker)

        while True:
            chunk = await queue.get()
            if chunk is None:
                break
            yield chunk

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/pipeline/full")
async def api_run_full_pipeline(body: PipelineFullRequest):
    """执行全流程 6 步（SSE 流式返回日志）"""
    steps = ["topics", "script", "audio", "video", "upload", "analytics"]
    step_names = ["💡 检查/生成选题", "📝 生成脚本", "🎙️ TTS 配音", "🎬 视频合成", "⬆️ 上传 YouTube", "📊 数据追踪"]

    async def event_stream():
        loop = asyncio.get_event_loop()
        queue: asyncio.Queue = asyncio.Queue()
        topic_id = body.topic_id
        error_occurred = False

        for i, step in enumerate(steps):
            if error_occurred:
                break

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
    topics = _load_topics(channel)
    status_counts = {}
    for t in topics:
        s = t.get("status", "unknown")
        status_counts[s] = status_counts.get(s, 0) + 1

    # Top 5 pending
    pending = [t for t in topics if t.get("status") == "pending"]
    pending.sort(key=lambda t: t.get("estimated_virality", 0), reverse=True)
    top5 = pending[:5]

    return {
        "total": len(topics),
        "status_counts": status_counts,
        "top_pending": top5,
    }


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

# 挂载静态文件目录（必须在所有 API 路由之后）
app.mount("/", StaticFiles(directory=str(ROOT / "web" / "static"), html=True), name="static")
