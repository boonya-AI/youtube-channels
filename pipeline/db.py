from __future__ import annotations

"""
SQLite 数据库层 — YouTube 频道自动化生产系统

替代 topics.yaml 的文件读写，提供事务安全的状态管理。
数据库文件: data/youtube_channels.db（自动创建）
首次启动时自动从 topics.yaml 迁移历史数据。

使用方式:
    from db import get_db
    db = get_db()
    topics = db.list_topics("science-life")
    db.update_topic_status("science-life", "001", "scripting")
"""

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

# ─── 内容生命周期状态（产品规划 6.2）───
# pending → scripting → producing → ready → scheduled → published
STATUS_PENDING   = "pending"
STATUS_SCRIPTING = "scripting"
STATUS_PRODUCING = "producing"
STATUS_READY     = "ready"       # 成片就绪，待发布（阶段二新增）
STATUS_SCHEDULED = "scheduled"   # 已排期
STATUS_PUBLISHED = "published"

STATUS_FLOW = [
    STATUS_PENDING, STATUS_SCRIPTING, STATUS_PRODUCING,
    STATUS_READY, STATUS_SCHEDULED, STATUS_PUBLISHED,
]
VALID_STATUSES = set(STATUS_FLOW)

ROOT = Path(__file__).parent.parent
DB_DIR = ROOT / "data"
DB_PATH = DB_DIR / "youtube_channels.db"

# 线程本地存储，每个线程独立连接
_local = threading.local()


def get_db() -> "Database":
    """获取当前线程的 Database 单例"""
    if not hasattr(_local, "db") or _local.db is None:
        _local.db = Database(DB_PATH)
    return _local.db


def close_db():
    """关闭当前线程的数据库连接"""
    if hasattr(_local, "db") and _local.db is not None:
        _local.db.close()
        _local.db = None


class Database:
    """SQLite 数据库封装，提供选题和流水线相关的 CRUD 操作"""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[sqlite3.Connection] = None
        self._connect()
        self._create_tables()
        self._auto_migrate_from_yaml()

    def _connect(self):
        """建立数据库连接"""
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,  # 我们用 threading.local 管理连接
            timeout=10,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")  # WAL 模式，读写不互斥
        self._conn.execute("PRAGMA foreign_keys=ON")

    def close(self):
        """关闭连接"""
        if self._conn:
            self._conn.close()
            self._conn = None

    def _create_tables(self):
        """创建表结构"""
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS topics (
                id          TEXT NOT NULL,
                channel     TEXT NOT NULL,
                topic       TEXT NOT NULL,
                status      TEXT NOT NULL DEFAULT 'pending',
                category    TEXT NOT NULL DEFAULT '',
                estimated_virality INTEGER NOT NULL DEFAULT 0,
                hook        TEXT NOT NULL DEFAULT '',
                keywords    TEXT NOT NULL DEFAULT '[]',    -- JSON array
                key_points  TEXT NOT NULL DEFAULT '[]',    -- JSON array
                created_at  TEXT NOT NULL DEFAULT '',
                published_at TEXT NOT NULL DEFAULT '',
                video_id    TEXT NOT NULL DEFAULT '',
                views       INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (id, channel)
            );

            CREATE INDEX IF NOT EXISTS idx_topics_channel_status
                ON topics(channel, status);

            CREATE INDEX IF NOT EXISTS idx_topics_channel_virality
                ON topics(channel, estimated_virality DESC);

            CREATE TABLE IF NOT EXISTS pipeline_runs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                channel     TEXT NOT NULL,
                topic_id    TEXT NOT NULL DEFAULT '',
                step        TEXT NOT NULL,
                status      TEXT NOT NULL DEFAULT 'running',  -- running / success / failed
                started_at  TEXT NOT NULL,
                finished_at TEXT NOT NULL DEFAULT '',
                error       TEXT NOT NULL DEFAULT '',
                retry_count INTEGER NOT NULL DEFAULT 0,       -- 失败重试次数（S2-4）
                failed_step TEXT NOT NULL DEFAULT ''           -- 失败所在步骤（S2-4）
            );

            CREATE INDEX IF NOT EXISTS idx_pipeline_runs_channel
                ON pipeline_runs(channel, started_at DESC);

            CREATE TABLE IF NOT EXISTS pipeline_run_logs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id      INTEGER NOT NULL REFERENCES pipeline_runs(id),
                text        TEXT NOT NULL,
                logged_at   TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_run_logs_run_id
                ON pipeline_run_logs(run_id);

            -- 发布排期（阶段三 S3-1）
            CREATE TABLE IF NOT EXISTS publish_schedule (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_id      TEXT NOT NULL,
                channel       TEXT NOT NULL,
                scheduled_at  TEXT NOT NULL,              -- ISO 8601 本地时间
                status        TEXT NOT NULL DEFAULT 'scheduled',  -- scheduled/published/failed/cancelled
                video_id      TEXT NOT NULL DEFAULT '',
                published_at  TEXT NOT NULL DEFAULT '',
                error         TEXT NOT NULL DEFAULT '',
                created_at    TEXT NOT NULL DEFAULT '',
                UNIQUE(topic_id, channel)
            );
            CREATE INDEX IF NOT EXISTS idx_publish_schedule_time
                ON publish_schedule(status, scheduled_at);

            -- YouTube Data API 配额用量（发布闸门 / 配额监控）
            CREATE TABLE IF NOT EXISTS api_quota_usage (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                channel     TEXT NOT NULL,
                action      TEXT NOT NULL,               -- videos.insert / thumbnails.set / ...
                units       INTEGER NOT NULL DEFAULT 0,
                video_id    TEXT NOT NULL DEFAULT '',
                created_at  TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_quota_created
                ON api_quota_usage(created_at);
        """)
        # 旧库补列（CREATE TABLE IF NOT EXISTS 不会为已存在的表加列）
        self._ensure_column("pipeline_runs", "retry_count", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("pipeline_runs", "failed_step", "TEXT NOT NULL DEFAULT ''")
        self._conn.commit()

    def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        """为已存在的表补充缺失列（幂等）。"""
        cols = {r["name"] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ─── 自动迁移 ───

    def _auto_migrate_from_yaml(self):
        """首次启动时，从 topics.yaml 导入历史数据"""
        # 检查是否已有数据（如果有则跳过迁移）
        count = self._conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
        if count > 0:
            return

        # 扫描所有频道的 topics.yaml
        channels_dir = ROOT / "channels"
        if not channels_dir.exists():
            return

        for ch_dir in channels_dir.iterdir():
            if not ch_dir.is_dir():
                continue
            topics_yaml = ch_dir / "topics" / "topics.yaml"
            if not topics_yaml.exists():
                continue

            try:
                with open(topics_yaml, encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                topics = data.get("topics") or []
                if topics:
                    self._import_topics_from_list(ch_dir.name, topics)
            except Exception:
                pass  # 迁移失败不影响启动

    def _import_topics_from_list(self, channel: str, topics: list[dict]):
        """将选题列表批量导入数据库"""
        for t in topics:
            try:
                self._conn.execute("""
                    INSERT OR IGNORE INTO topics
                    (id, channel, topic, status, category, estimated_virality,
                     hook, keywords, key_points, created_at, published_at,
                     video_id, views)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    t.get("id", ""),
                    channel,
                    t.get("topic", ""),
                    t.get("status", "pending"),
                    t.get("category", ""),
                    t.get("estimated_virality", 0),
                    t.get("hook", ""),
                    json.dumps(t.get("keywords", []), ensure_ascii=False),
                    json.dumps(t.get("key_points", []), ensure_ascii=False),
                    t.get("created_at", ""),
                    t.get("published_at", ""),
                    t.get("video_id", ""),
                    t.get("views", 0),
                ))
            except Exception:
                pass
        self._conn.commit()

    # ─── 选题 CRUD ───

    def list_topics(self, channel: str, status: Optional[str] = None) -> list[dict]:
        """获取选题列表"""
        if status and status != "all":
            rows = self._conn.execute(
                "SELECT * FROM topics WHERE channel=? AND status=? ORDER BY estimated_virality DESC",
                (channel, status)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM topics WHERE channel=? ORDER BY estimated_virality DESC",
                (channel,)
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def list_content(self, channel: str = "", status: str = "",
                     keyword: str = "", limit: int = 200) -> list[dict]:
        """
        统一内容查询（S2-2）：跨频道/单频道，按状态与关键词筛选。
        基于 topics 表，附加产物存在性，供内容中心「视频库」使用。
        """
        sql = "SELECT * FROM topics WHERE 1=1"
        args: list = []
        if channel:
            sql += " AND channel=?"
            args.append(channel)
        if status and status != "all":
            if status not in VALID_STATUSES:
                return []
            sql += " AND status=?"
            args.append(status)
        if keyword:
            kw = f"%{keyword}%"
            sql += " AND (topic LIKE ? OR hook LIKE ?)"
            args.extend([kw, kw])
        sql += " ORDER BY estimated_virality DESC LIMIT ?"
        args.append(limit)
        rows = self._conn.execute(sql, args).fetchall()
        return [self._row_to_dict(r) for r in rows]

    @staticmethod
    def normalize_status(status: str) -> str:
        """校验状态值，非法状态抛 ValueError。"""
        if status not in VALID_STATUSES:
            raise ValueError(f"非法状态 {status!r}，合法值：{', '.join(STATUS_FLOW)}")
        return status

    def get_topic(self, channel: str, topic_id: str) -> Optional[dict]:
        """获取单个选题"""
        topic_id = topic_id.zfill(3)
        row = self._conn.execute(
            "SELECT * FROM topics WHERE id=? AND channel=?",
            (topic_id, channel)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def add_topics(self, channel: str, topics: list[dict]) -> int:
        """批量新增选题，返回成功插入数量"""
        inserted = 0
        for t in topics:
            try:
                self._conn.execute("""
                    INSERT OR IGNORE INTO topics
                    (id, channel, topic, status, category, estimated_virality,
                     hook, keywords, key_points, created_at, published_at,
                     video_id, views)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    t.get("id", "").zfill(3),
                    channel,
                    t.get("topic", ""),
                    t.get("status", "pending"),
                    t.get("category", ""),
                    t.get("estimated_virality", 0),
                    t.get("hook", ""),
                    json.dumps(t.get("keywords", []), ensure_ascii=False),
                    json.dumps(t.get("key_points", []), ensure_ascii=False),
                    t.get("created_at", datetime.now().strftime("%Y-%m-%d")),
                    t.get("published_at", ""),
                    t.get("video_id", ""),
                    t.get("views", 0),
                ))
                inserted += 1
            except Exception:
                pass
        self._conn.commit()
        return inserted

    def update_topic_status(self, channel: str, topic_id: str, new_status: str) -> bool:
        """更新选题状态，返回是否成功"""
        topic_id = topic_id.zfill(3)
        cursor = self._conn.execute(
            "UPDATE topics SET status=? WHERE id=? AND channel=?",
            (new_status, topic_id, channel)
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def update_topic_after_upload(self, channel: str, topic_id: str, video_id: str):
        """上传后更新选题状态为 published"""
        topic_id = topic_id.zfill(3)
        today = datetime.now().strftime("%Y-%m-%d")
        self._conn.execute(
            "UPDATE topics SET status='published', video_id=?, published_at=? WHERE id=? AND channel=?",
            (video_id, today, topic_id, channel)
        )
        self._conn.commit()

    def update_topic_views(self, channel: str, stats: dict[str, dict]):
        """批量更新选题播放量"""
        for vid_id, s in stats.items():
            self._conn.execute(
                "UPDATE topics SET views=? WHERE video_id=? AND channel=?",
                (s.get("views", 0), vid_id, channel)
            )
        self._conn.commit()

    def get_next_topic_by_status(self, channel: str, status: str) -> Optional[dict]:
        """获取指定状态中潜力最高的选题"""
        row = self._conn.execute(
            "SELECT * FROM topics WHERE channel=? AND status=? ORDER BY estimated_virality DESC LIMIT 1",
            (channel, status)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_topic_stats(self, channel: str) -> dict:
        """获取选题统计"""
        rows = self._conn.execute(
            "SELECT status, COUNT(*) as cnt FROM topics WHERE channel=? GROUP BY status",
            (channel,)
        ).fetchall()
        status_counts = {r["status"]: r["cnt"] for r in rows}

        # Top 5 pending
        top_pending = self.list_topics(channel, "pending")[:5]

        total = sum(status_counts.values())
        return {
            "total": total,
            "status_counts": status_counts,
            "top_pending": top_pending,
        }

    def get_existing_topic_names(self, channel: str) -> list[str]:
        """获取频道所有选题的标题列表（用于去重）"""
        rows = self._conn.execute(
            "SELECT topic FROM topics WHERE channel=?",
            (channel,)
        ).fetchall()
        return [r["topic"] for r in rows]

    def get_next_topic_id(self, channel: str) -> str:
        """获取下一个可用选题 ID"""
        row = self._conn.execute(
            "SELECT MAX(CAST(id AS INTEGER)) as max_id FROM topics WHERE channel=?",
            (channel,)
        ).fetchone()
        max_id = row["max_id"] if row and row["max_id"] else 0
        return str(max_id + 1).zfill(3)

    # ─── Pipeline Runs ───

    def start_pipeline_run(self, channel: str, step: str, topic_id: str = "") -> int:
        """开始一次 pipeline 执行记录"""
        cursor = self._conn.execute("""
            INSERT INTO pipeline_runs (channel, topic_id, step, status, started_at)
            VALUES (?, ?, ?, 'running', ?)
        """, (channel, topic_id, step, datetime.now().isoformat()))
        self._conn.commit()
        return cursor.lastrowid

    def finish_pipeline_run(self, run_id: int, status: str = "success",
                            error: str = "", failed_step: str = ""):
        """结束一次 pipeline 执行记录（失败时记 failed_step 供重试定位）"""
        self._conn.execute(
            """UPDATE pipeline_runs
               SET status=?, finished_at=?, error=?, failed_step=?
               WHERE id=?""",
            (status, datetime.now().isoformat(), error, failed_step, run_id)
        )
        self._conn.commit()

    def increment_run_retry(self, run_id: int) -> None:
        """累加重试次数"""
        self._conn.execute(
            "UPDATE pipeline_runs SET retry_count=retry_count+1 WHERE id=?", (run_id,)
        )
        self._conn.commit()

    def add_run_log(self, run_id: int, text: str):
        """添加执行日志"""
        self._conn.execute(
            "INSERT INTO pipeline_run_logs (run_id, text, logged_at) VALUES (?, ?, ?)",
            (run_id, text, datetime.now().isoformat())
        )
        self._conn.commit()

    def list_recent_runs(self, channel: str = "", limit: int = 20,
                         status_filter: str = "") -> list[dict]:
        """获取最近的 pipeline 执行记录。channel 为空=跨频道聚合（S2-4）。"""
        sql = "SELECT * FROM pipeline_runs WHERE 1=1"
        args: list = []
        if channel:
            sql += " AND channel=?"
            args.append(channel)
        if status_filter and status_filter != "all":
            sql += " AND status=?"
            args.append(status_filter)
        sql += " ORDER BY started_at DESC LIMIT ?"
        args.append(limit)
        rows = self._conn.execute(sql, args).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            logs = self._conn.execute(
                "SELECT text FROM pipeline_run_logs WHERE run_id=? ORDER BY id DESC LIMIT 3",
                (d["id"],)
            ).fetchall()
            d["recent_logs"] = [x["text"] for x in reversed(logs)]
            result.append(d)
        return result

    # ─── 发布排期（阶段三 S3-1） ───

    def add_schedule(self, channel: str, topic_id: str, scheduled_at: str) -> int:
        """创建排期；同 topic+channel 唯一，重复则更新。"""
        topic_id = topic_id.zfill(3)
        now = datetime.now().isoformat()
        self._conn.execute("""
            INSERT INTO publish_schedule
                (topic_id, channel, scheduled_at, status, created_at)
            VALUES (?, ?, ?, 'scheduled', ?)
            ON CONFLICT(topic_id, channel) DO UPDATE SET
                scheduled_at=excluded.scheduled_at,
                status='scheduled', error='', video_id='', published_at=''
        """, (topic_id, channel, scheduled_at, now))
        self._conn.commit()
        row = self._conn.execute(
            "SELECT id FROM publish_schedule WHERE topic_id=? AND channel=?",
            (topic_id, channel)
        ).fetchone()
        return row["id"] if row else 0

    def list_schedules(self, channel: str = "", status: str = "",
                       limit: int = 100) -> list[dict]:
        """排期列表，可跨频道。"""
        sql = "SELECT * FROM publish_schedule WHERE 1=1"
        args: list = []
        if channel:
            sql += " AND channel=?"
            args.append(channel)
        if status and status != "all":
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY scheduled_at ASC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def get_due_schedules(self, before: str = "") -> list[dict]:
        """取到期未发布的排期（供执行器消费；本期只留接口不自动执行）。"""
        if not before:
            before = datetime.now().isoformat()
        rows = self._conn.execute("""
            SELECT * FROM publish_schedule
            WHERE status='scheduled' AND scheduled_at<=?
            ORDER BY scheduled_at ASC
        """, (before,)).fetchall()
        return [dict(r) for r in rows]

    def update_schedule(self, schedule_id: int, **fields) -> bool:
        """更新排期字段（status/video_id/published_at/error/scheduled_at）。"""
        allowed = {"status", "video_id", "published_at", "error", "scheduled_at"}
        pairs = [(k, v) for k, v in fields.items() if k in allowed]
        if not pairs:
            return False
        sql = "UPDATE publish_schedule SET " + ", ".join(f"{k}=?" for k, _ in pairs) + " WHERE id=?"
        args = [v for _, v in pairs] + [schedule_id]
        self._conn.execute(sql, args)
        self._conn.commit()
        return True

    def delete_schedule(self, schedule_id: int) -> bool:
        cursor = self._conn.execute("DELETE FROM publish_schedule WHERE id=?", (schedule_id,))
        self._conn.commit()
        return cursor.rowcount > 0

    # ─── YouTube Data API 配额用量（发布闸门） ───

    def record_quota(self, channel: str, action: str, units: int,
                     video_id: str = "") -> int:
        """记录一次 API 配额消耗。"""
        cur = self._conn.execute("""
            INSERT INTO api_quota_usage (channel, action, units, video_id, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (channel, action, int(units), video_id, datetime.now().isoformat()))
        self._conn.commit()
        return cur.lastrowid

    def quota_used_since(self, since: str) -> int:
        """统计指定时间之后的配额消耗。"""
        row = self._conn.execute(
            "SELECT COALESCE(SUM(units),0) AS u FROM api_quota_usage WHERE created_at>=?",
            (since,)
        ).fetchone()
        return int(row["u"] if row else 0)

    def quota_used_today(self) -> int:
        """今日（本地时间）配额消耗；YouTube 配额按美西时间重置，此处做保守估算。"""
        return self.quota_used_since(datetime.now().replace(
            hour=0, minute=0, second=0, microsecond=0).isoformat())

    def list_quota_usage(self, limit: int = 50) -> list[dict]:
        """最近的配额消耗明细。"""
        rows = self._conn.execute(
            "SELECT * FROM api_quota_usage ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ─── YAML 导出（兼容/备份） ───

    def export_topics_to_yaml(self, channel: str) -> Path:
        """将数据库中的选题导出为 topics.yaml"""
        topics = self.list_topics(channel)
        export_path = ROOT / "channels" / channel / "topics" / "topics.yaml"
        export_path.parent.mkdir(parents=True, exist_ok=True)

        # 转换为 YAML 格式（保持原格式）
        yaml_topics = []
        for t in topics:
            entry = {
                "id": t["id"],
                "topic": t["topic"],
                "status": t["status"],
                "category": t["category"],
                "estimated_virality": t["estimated_virality"],
                "hook": t["hook"],
                "keywords": t["keywords"],
                "key_points": t["key_points"],
                "created_at": t["created_at"],
                "published_at": t["published_at"],
                "video_id": t["video_id"],
                "views": t["views"],
            }
            yaml_topics.append(entry)

        with open(export_path, "w", encoding="utf-8") as f:
            yaml.dump(
                {"topics": yaml_topics},
                f,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
            )

        return export_path

    # ─── 工具方法 ───

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        """将 sqlite3.Row 转为 dict，处理 JSON 字段"""
        d = dict(row)
        # 反序列化 JSON 字段
        for field in ("keywords", "key_points"):
            if field in d and isinstance(d[field], str):
                try:
                    d[field] = json.loads(d[field])
                except (json.JSONDecodeError, TypeError):
                    d[field] = []
        return d
