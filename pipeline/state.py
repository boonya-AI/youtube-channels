from __future__ import annotations

"""
Pipeline 状态管理器 — 统一工作目录、步骤依赖检查、运行锁

解决的核心问题：
  1. 临时目录散落 → 统一 staging 目录结构
  2. 步骤可乱序执行 → 前置依赖强制检查
  3. 并发执行冲突 → 文件锁 + 运行状态标记
  4. Web 端体验差 → 提供结构化状态查询 API

目录规范：
  channels/{channel}/staging/{topic_id}/     ← 工作根目录（临时+产物）
      ├── script/                            ← 脚本（从 scripts/ 链接或复制）
      ├── images/                            ← 分镜图片（从 images/ 链接或复制）
      ├── audio/                             ← 配音音频（从 audio/ 链接或复制）
      │   ├── {topic_id}.mp3                 ← 完整合并音频
      │   ├── {topic_id}_timeline.json       ← 时间轴
      │   └── {topic_id}_shots/              ← 分镜独立音频
      ├── video/                             ← 合成视频（最终产出）
      └── state.json                         ← 步骤完成状态（核心）

state.json 格式：
  {
    "topic_id": "001",
    "channel": "science-life",
    "steps": {
      "topics":    {"status": "done", "at": "..."},
      "script":    {"status": "done", "at": "...", "output": "scripts/001_xxx.md"},
      "images":    {"status": "done", "at": "...", "output": "images/001/"},
      "audio":     {"status": "done", "at": "...", "output": "audio/001.mp3"},
      "video":     {"status": "done", "at": "...", "output": "videos/001.mp4"},
      "upload":    {"status": "done", "at": "...", "video_id": "xxxx"},
      "analytics": {"status": "done", "at": "..."}
    },
    "lock": null | {"holder": "web|cli", "pid": xxx, "step": "script", "since": "..."}
  }

用法：
  from pipeline.state import PipelineState
  state = PipelineState("science-life", "001")
  
  # 检查前置步骤
  ok, msg = state.check_prerequisite("video")  # 需要 script+images+audio 完成
  
  # 获取运行锁
  if state.try_lock("web", "script"):
      try:
          # ... 执行步骤 ...
          state.mark_done("script", output="scripts/001_xxx.md")
      finally:
          state.release_lock()
  
  # 查询完整状态（供前端 API 用）
  status = state.get_status()  → dict

  # 获取 staging 目录路径
  staging_dir = state.staging_dir  → Path
"""

import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

# Windows 编码修复
if sys.platform == "win32":
    import io
    if sys.stdout.encoding != 'utf-8':
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent

# ═══════════════════════════════ 步骤定义 ═══════════════════════════════

# 步骤顺序和前置依赖
STEP_DEFS = [
    {"id": "topics",    "name": "检查/生成选题",     "emoji": "\U0001f4a1", "prerequisites": []},
    {"id": "script",    "name": "生成视频脚本",       "emoji": "\U0001f4dd", "prerequisites": ["topics"]},
    {"id": "images",    "name": "生成分镜图片",       "emoji": "\U0001f5bc\ufe0f", "prerequisites": ["script"]},
    {"id": "audio",     "name": "TTS 配音合成",       "emoji": "\U0001f399\ufe0f", "prerequisites": ["script"]},
    {"id": "video",     "name": "视频合成",           "emoji": "\U0001f3ac", "prerequisites": ["images", "audio"]},
    {"id": "upload",    "name": "上传到 YouTube",     "emoji": "⬆️",  "prerequisites": ["video"]},
    {"id": "analytics", "name": "数据追踪",           "emoji": "\U0001f4ca", "prerequisites": []},  # 独立步骤
]

# 不需要 topic_id 的步骤（全局级别）
GLOBAL_STEPS = {"topics", "analytics"}

# 全局锁文件路径
_GLOBAL_LOCK_PATH = ROOT / ".pipeline_lock"

# 线程安全：内存中的锁引用
_mem_lock = threading.Lock()


def get_step_def(step_id: str) -> dict | None:
    """获取步骤定义"""
    for s in STEP_DEFS:
        if s["id"] == step_id:
            return s
    return None


def get_step_order(step_id: str) -> int:
    """获取步骤顺序号（从 1 开始）"""
    for i, s in enumerate(STEP_DEFS):
        if s["id"] == step_id:
            return i + 1
    return 99


def get_all_step_ids() -> list[str]:
    return [s["id"] for s in STEP_DEFS]


# ═══════════════════════════════ 主类 ═══════════════════════════════

class PipelineState:
    """
    管理单个 channel + topic 的 pipeline 运行状态。
    
    线程安全，可在 Web 多线程环境中使用。
    """

    def __init__(self, channel: str, topic_id: str = ""):
        self.channel = channel
        self.topic_id = topic_id
        self.channel_dir = ROOT / "channels" / channel
        # staging 工作目录
        if topic_id:
            self.staging_dir = self.channel_dir / "staging" / topic_id
        else:
            # 全局步骤（topics/analytics）用频道级 staging
            self.staging_dir = self.channel_dir / "staging" / "_global"
        self.state_file = self.staging_dir / "state.json"

    # ──────────────── 目录管理 ────────────────

    def ensure_staging(self) -> Path:
        """确保 staging 目录存在，返回路径"""
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        return self.staging_dir

    def cleanup_staging(self) -> None:
        """清理 staging 目录（仅在全部完成后可选调用）"""
        import shutil
        if self.staging_dir.exists():
            shutil.rmtree(self.staging_dir, ignore_errors=True)

    def get_work_dir(self, step_id: str) -> Path:
        """获取指定步骤的工作子目录"""
        self.ensure_staging()
        # 每个步骤可以有自己的子目录（目前统一用 staging 根目录）
        return self.staging_dir

    # ──────────────── 状态读写 ────────────────

    def _read_state(self) -> dict:
        """读取 state.json，不存在则返回空结构"""
        if not self.state_file.exists():
            return {
                "topic_id": self.topic_id,
                "channel": self.channel,
                "steps": {},
                "lock": None,
            }
        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, Exception):
            return {
                "topic_id": self.topic_id,
                "channel": self.channel,
                "steps": {},
                "lock": None,
            }

    def _write_state(self, data: dict) -> None:
        """写入 state.json（原子写入）"""
        self.ensure_staging()
        tmp_path = self.state_file.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.state_file)

    def mark_done(self, step_id: str, output: str = "", extra: dict = None) -> None:
        """标记步骤为已完成"""
        with _mem_lock:
            data = self._read_state()
            now = datetime.now().isoformat()
            entry = {
                "status": "done",
                "at": now,
            }
            if output:
                entry["output"] = output
            if extra:
                entry.update(extra)
            data["steps"][step_id] = entry
            self._write_state(data)

    def mark_failed(self, step_id: str, error: str = "") -> None:
        """标记步骤为失败"""
        with _mem_lock:
            data = self._read_state()
            data["steps"][step_id] = {
                "status": "failed",
                "at": datetime.now().isoformat(),
                "error": error,
            }
            self._write_state(data)

    def reset_step(self, step_id: str) -> None:
        """重置某个步骤的状态（用于重新执行）"""
        with _mem_lock:
            data = self._read_state()
            data["steps"].pop(step_id, None)
            self._write_state(data)

    def is_step_done(self, step_id: str) -> bool:
        """检查步骤是否已完成"""
        data = self._read_state()
        step = data.get("steps", {}).get(step_id)
        return step is not None and step.get("status") == "done"

    def get_step_status(self, step_id: str) -> str:
        """获取步骤状态：done / failed / pending / (空字符串=未知)"""
        data = self._read_state()
        step = data.get("steps", {}).get(step_id)
        if not step:
            return "pending"
        return step.get("status", "pending")

    # ──────────────── 前置依赖检查 ────────────────

    def check_prerequisite(self, step_id: str) -> tuple[bool, str]:
        """
        检查步骤的前置依赖是否满足。
        
        Returns:
            (True, "") — 前置已满足，可以执行
            (False, "原因") — 前置未满足，不能执行
        """
        step_def = get_step_def(step_id)
        if not step_def:
            return False, f"未知步骤: {step_id}"

        prereqs = step_def.get("prerequisites", [])
        data = self._read_state()

        for prereq_id in prereqs:
            prereq_status = data.get("steps", {}).get(prereq_id)
            recorded_done = prereq_status is not None and prereq_status.get("status") == "done"
            # 兜底：CLI 流程不写 state.json，但产物文件可能已存在。
            # 与 get_status() 保持一致，用实际文件判断，避免 CLI 跑完后 Web 端误判前置未完成。
            file_done = self._check_output_files(prereq_id)
            if not recorded_done and not file_done:
                prereq_def = get_step_def(prereq_id)
                prereq_name = prereq_def["name"] if prereq_def else prereq_id
                return False, f"前置步骤「{prereq_name}」尚未完成，请先执行 Step {get_step_order(prereq_id)}"

        return True, ""

    # ──────────────── 运行锁 ────────────────

    def try_lock(self, holder: str = "web", step: str = "") -> bool:
        """
        尝试获取运行锁（防止并发）。
        
        Args:
            holder: 锁持有者标识（"web" 或 "cli"）
            step: 当前正在执行的步骤
        
        Returns:
            True — 成功获取锁
            False — 锁已被其他进程/线程持有
        """
        with _mem_lock:
            # 先检查内存级锁文件
            lock_info = self._get_lock_info()
            if lock_info and self._is_lock_alive(lock_info):
                return False

            # 写入锁
            self._write_lock(holder, step)
            return True

    def release_lock(self) -> None:
        """释放运行锁"""
        with _mem_lock:
            data = self._read_state()
            data["lock"] = None
            self._write_state(data)

    def _get_lock_info(self) -> dict | None:
        """获取当前锁信息"""
        data = self._read_state()
        return data.get("lock")

    def _write_lock(self, holder: str, step: str) -> None:
        """写入锁信息"""
        data = self._read_state()
        data["lock"] = {
            "holder": holder,
            "pid": os.getpid(),
            "step": step,
            "since": datetime.now().isoformat(),
        }
        self._write_state(data)

    @staticmethod
    def _is_lock_alive(lock_info: dict) -> bool:
        """检查锁是否仍然有效（进程是否存活）"""
        if not lock_info:
            return False
        pid = lock_info.get("pid")
        if pid:
            try:
                # 检查进程是否存在
                os.kill(pid, 0)
                return True
            except (OSError, ProcessLookupError):
                return False  # 进程已死，锁失效
        # 如果没有 pid 信息，默认认为锁有效（保守策略）
        since = lock_info.get("since", "")
        if since:
            try:
                lock_time = datetime.fromisoformat(since)
                # 锁超过 30 分钟视为过期
                if (datetime.now() - lock_time).total_seconds() > 1800:
                    return False
            except (ValueError, TypeError):
                pass
        return True

    # ──────────────── 结构化状态查询（供 API 使用） ────────────────

    def get_status(self) -> dict:
        """
        返回完整的 pipeline 状态，供前端展示和 API 返回。
        
        包含：
          - 各步骤状态 + 完成时间 + 输出路径
          - 锁状态
          - 产出物存在性检查
        """
        data = self._read_state()
        steps_status = []

        for step_def in STEP_DEFS:
            sid = step_def["id"]
            recorded = data.get("steps", {}).get(sid, {})
            
            # 双重检查：除了 state.json 记录，还检查实际文件是否存在
            file_exists = self._check_output_files(sid)
            
            # 如果文件存在但 state.json 没记录，自动补录
            if file_exists and not recorded:
                recorded = {"status": "done", "at": "", "output": "(auto-detected)"}
                data["steps"][sid] = recorded
            
            status = recorded.get("status", "pending")
            if status == "pending" and file_exists:
                status = "done"  # 文件实际存在，视为完成
            
            steps_status.append({
                **step_def,
                "order": get_step_order(sid),
                "status": status,
                "at": recorded.get("at", ""),
                "output": recorded.get("output", ""),
                "file_exists": file_exists,
                "error": recorded.get("error", ""),
                "runner": recorded.get("runner", ""),
                "video_id": recorded.get("video_id", ""),
            })

        lock_info = data.get("lock")
        is_locked = lock_info is not None and self._is_lock_alive(lock_info)

        return {
            "channel": self.channel,
            "topic_id": self.topic_id,
            "staging_dir": str(self.staging_dir),
            "staging_exists": self.staging_dir.exists(),
            "steps": steps_status,
            "lock": {
                "is_locked": is_locked,
                "info": lock_info if is_locked else None,
            },
            "last_updated": datetime.fromtimestamp(
                self.state_file.stat().st_mtime
            ).isoformat() if self.state_file.exists() else "",
        }

    def _check_output_files(self, step_id: str) -> bool:
        """
        通过检查实际文件来判断步骤是否已完成。
        这是兜底检测，即使 state.json 丢失也能恢复状态。
        """
        ch = self.channel_dir
        tid = self.topic_id

        if step_id == "script":
            # 检查 scripts/ 下是否有该 topic 的脚本
            scripts_dir = ch / "scripts"
            if scripts_dir.exists():
                return len(list(scripts_dir.glob(f"{tid}_*.md"))) > 0
            return False

        elif step_id == "images":
            # 检查 images/{topic_id}/ 下是否有图片
            img_dir = ch / "images" / tid
            if img_dir.exists():
                return len(list(img_dir.glob("*.jpg"))) > 0
            return False

        elif step_id == "audio":
            # 检查 audio/ 下是否有完整音频或分镜音频
            audio_dir = ch / "audio"
            if audio_dir.exists():
                full_audio = audio_dir / f"{tid}.mp3"
                shots_dir = audio_dir / f"{tid}_shots"
                if full_audio.exists():
                    return True
                if shots_dir.exists() and len(list(shots_dir.glob("*.mp3"))) > 0:
                    return True
            return False

        elif step_id == "video":
            video_path = ch / "videos" / f"{tid}.mp4"
            return video_path.exists()

        elif step_id == "upload":
            # 检查数据库中选题状态是否为 published/scheduled
            try:
                from db import get_db
                topic = get_db().get_topic(self.channel, tid)
                if topic:
                    return topic.get("status") in ("published", "scheduled")
            except Exception:
                pass
            return False

        elif step_id in ("topics", "analytics"):
            # 这两个步骤不好通过文件判断，只看 state.json
            return False

        return False

    # ──────────────── 便捷方法 ────────────────

    def get_next_pending_step(self) -> str | None:
        """返回下一个未完成的步骤 ID，全部完成则返回 None"""
        for step_def in STEP_DEFS:
            sid = step_def["id"]
            status = self.get_step_status(sid)
            if status != "done":
                return sid
        return None

    def get_progress_percent(self) -> int:
        """返回整体进度百分比（完成的步骤数 / 总步骤数）"""
        done = sum(1 for s in STEP_DEFS if self.is_step_done(s["id"]))
        return int(done / len(STEP_DEFS) * 100)

    def summary_text(self) -> str:
        """生成人类可读的状态摘要文本"""
        status = self.get_status()
        lines = [f"\n📋 Pipeline 状态 [{self.channel}/{self.topic_id or '_global'}]"]
        lines.append("=" * 40)
        
        for step in status["steps"]:
            icon = "✅" if step["status"] == "done" else "❌" if step["status"] == "failed" else "⏳"
            at = f" (@{step['at'][:16]})" if step['at'] else ""
            lines.append(f"  {icon} Step {step['order']}: {step['emoji']} {step['name']}{at}")
        
        lock = status["lock"]
        if lock["is_locked"]:
            lines.append(f"\n🔒 运行中: holder={lock['info'].get('holder')}, step={lock['info'].get('step')}")
        
        lines.append(f"\n进度: {self.get_progress_percent()}%")
        return "\n".join(lines)




