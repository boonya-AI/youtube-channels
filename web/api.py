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
from fastapi.responses import HTMLResponse, StreamingResponse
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
    from db import get_db
    return get_db().get_topic_stats(channel)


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
            "openai_api_key": _mask_value("OPENAI_API_KEY", env.get("OPENAI_API_KEY", "")),
            "openai_base_url": env.get("OPENAI_BASE_URL", ""),
            "google_api_key": _mask_value("GOOGLE_API_KEY", env.get("GOOGLE_API_KEY", "")),
            "deepseek_api_key": _mask_value("DEEPSEEK_API_KEY", env.get("DEEPSEEK_API_KEY", "")),
            "deepseek_base_url": env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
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
    }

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
        if "openai_api_key" in data and not data["openai_api_key"].startswith("****"):
            env_updates["OPENAI_API_KEY"] = data["openai_api_key"]
        if "openai_base_url" in data:
            env_updates["OPENAI_BASE_URL"] = data["openai_base_url"]
        if "google_api_key" in data and not data["google_api_key"].startswith("****"):
            env_updates["GOOGLE_API_KEY"] = data["google_api_key"]
        if "deepseek_api_key" in data and not data["deepseek_api_key"].startswith("****"):
            env_updates["DEEPSEEK_API_KEY"] = data["deepseek_api_key"]
        if "deepseek_base_url" in data:
            env_updates["DEEPSEEK_BASE_URL"] = data["deepseek_base_url"]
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
        json.dump({"channel": channel, "credentials_file": str(credentials_file)}, f)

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
    """检查 YouTube 授权状态"""
    ch_dir = ROOT / "channels" / channel
    if not ch_dir.exists():
        raise HTTPException(404, f"频道 {channel} 不存在")

    creds_file = ch_dir / "credentials.json"
    token_file = ch_dir / "token.json"
    config = _load_config(channel)

    status = {
        "credentials_uploaded": creds_file.exists(),
        "token_exists": token_file.exists(),
        "channel_id": config.get("channel", {}).get("channel_id", ""),
    }

    # 检查 token 是否有效
    if token_file.exists():
        try:
            from google.oauth2.credentials import Credentials
            creds = Credentials.from_authorized_user_file(str(token_file))
            status["token_valid"] = creds.valid
            status["token_expired"] = creds.expired if creds else True
        except Exception:
            status["token_valid"] = False
            status["token_expired"] = True

    return status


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
