from __future__ import annotations

"""
数据追踪器 - 每日拉取 YouTube 播放数据，生成周报，检测爆款
支持多频道、增量追踪、Markdown 周报导出

用法:
  python pipeline/analytics.py --channel science-life --report daily
  python pipeline/analytics.py --channel science-life --report weekly
  python pipeline/analytics.py --channel science-life --report daily --all-channels
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent


# ──────────────────────────── 配置加载 ────────────────────────────

def load_config(channel: str) -> dict:
    config_path = ROOT / "channels" / channel / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "template" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_topics(channel: str) -> list[dict]:
    """从数据库获取选题列表"""
    from db import get_db
    return get_db().list_topics(channel)


# ──────────────────────────── YouTube API 数据拉取 ────────────────────────────

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def get_credentials(channel: str, config: dict):
    """加载/刷新 OAuth 凭据，Data API 和 Analytics API 共用"""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        console.print("[red]❌ 缺少 Google API 依赖: pip install google-api-python-client google-auth-oauthlib[/red]")
        sys.exit(1)

    channel_dir = ROOT / "channels" / channel
    credentials_file = channel_dir / config.get("channel", {}).get("credentials_file", "credentials.json")
    token_file = channel_dir / "token.json"

    if not credentials_file.exists():
        console.print(f"[red]找不到凭据文件 {credentials_file}，请先完成 OAuth2 授权[/red]")
        sys.exit(1)

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_file, "w") as f:
            f.write(creds.to_json())

    return creds


def get_youtube_service(channel: str, config: dict):
    """获取 YouTube Data API 服务"""
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_credentials(channel, config))


def get_analytics_service(channel: str, config: dict):
    """获取 YouTube Analytics API 服务（报表接口，拿 CTR/观看时长/留存）"""
    from googleapiclient.discovery import build
    return build("youtubeAnalytics", "v2", credentials=get_credentials(channel, config))


# Analytics 报表可用指标（经真实 API 验证）
# 注意: impressions / impressionsClickThroughRate(CTR) 在 YouTube Analytics API 不受支持，
#       无 impressions 数据时 CTR 无从获取；能稳定拿到的是观看时长相关指标。
ANALYTICS_METRICS = "views,averageViewDuration,averageViewPercentage,estimatedMinutesWatched"
ANALYTICS_START_DATE = "2020-01-01"  # 长区间兜底：短区间在稀疏数据下会被 API 判为 not supported


def fetch_engagement_stats(analytics, video_ids: list[str], days: int = 0) -> dict[str, dict]:
    """按视频拉取平均观看时长/观看百分比等指标。

    设计理念：拿不到就留空（返回空 dict 或字段为 None），绝不抛异常中断主流程。
    CTR 因 API 不支持 impressions 指标而无法获取，字段恒为 None（留空）。
    """
    if not video_ids or analytics is None:
        return {}

    end = datetime.now().date() - timedelta(days=2)  # Analytics 数据有延迟，end 前推 2 天
    result: dict[str, dict] = {}

    try:
        resp = analytics.reports().query(
            ids="channel==MINE",
            startDate=ANALYTICS_START_DATE,
            endDate=end.isoformat(),
            metrics=ANALYTICS_METRICS,
            dimensions="video",
            filters="video==" + ",".join(video_ids),
            sort="-views",
            maxResults=50,
        ).execute()

        headers = [h.get("name", "") for h in resp.get("columnHeaders", [])]
        for row in resp.get("rows", []):
            d = dict(zip(headers, row))
            vid = d.get("video")
            if not vid:
                continue
            def _num(key, cast=float):
                v = d.get(key)
                if v is None or v == "":
                    return None
                try:
                    return cast(v)
                except (ValueError, TypeError):
                    return None

            result[vid] = {
                "ctr": None,  # API 不支持 impressions，CTR 无法获取，留空
                "avg_view_sec": _num("averageViewDuration", int),
                "avg_view_pct": round(_num("averageViewPercentage"), 1) if _num("averageViewPercentage") is not None else None,
                "watch_minutes": _num("estimatedMinutesWatched", int),
            }
    except Exception as e:
        console.print(f"[yellow]  ⚠ Analytics 报表拉取失败，相关字段留空: {e}[/yellow]")

    return result


def fetch_video_stats(youtube, video_ids: list[str]) -> dict[str, dict]:
    """批量获取视频统计数据，返回 {video_id: stats_dict}"""
    if not video_ids:
        return {}

    stats = {}
    # YouTube API 每次最多查询 50 个视频
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        try:
            response = youtube.videos().list(
                part="snippet,statistics,contentDetails",
                id=",".join(batch),
            ).execute()

            for item in response.get("items", []):
                vid_id = item["id"]
                s = item.get("statistics", {})
                snippet = item.get("snippet", {})
                stats[vid_id] = {
                    "title": snippet.get("title", ""),
                    "published_at": snippet.get("publishedAt", "")[:10],
                    "views": int(s.get("viewCount", 0)),
                    "likes": int(s.get("likeCount", 0)),
                    "comments": int(s.get("commentCount", 0)),
                    "fetched_at": datetime.now().strftime("%Y-%m-%d"),
                }
        except Exception as e:
            console.print(f"[yellow]获取视频数据失败: {e}[/yellow]")

    return stats


# ──────────────────────────── 数据存储 ────────────────────────────

def load_analytics_data(channel: str) -> dict:
    """加载历史数据"""
    analytics_dir = ROOT / "channels" / channel / "analytics"
    data_file = analytics_dir / "daily_report.yaml"
    if not data_file.exists():
        return {"snapshots": []}
    with open(data_file, encoding="utf-8") as f:
        return yaml.safe_load(f) or {"snapshots": []}


def save_analytics_data(channel: str, data: dict) -> None:
    analytics_dir = ROOT / "channels" / channel / "analytics"
    analytics_dir.mkdir(parents=True, exist_ok=True)
    data_file = analytics_dir / "daily_report.yaml"
    with open(data_file, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)


# ──────────────────────────── 爆款检测 ────────────────────────────

def detect_viral_videos(stats: dict[str, dict], config: dict) -> list[dict]:
    """检测爆款视频（播放量超过阈值）"""
    threshold = config.get("analytics", {}).get("alert_viral_threshold", 10000)
    viral = []
    for vid_id, s in stats.items():
        if s.get("views", 0) >= threshold:
            viral.append({"video_id": vid_id, **s})
    return sorted(viral, key=lambda x: x["views"], reverse=True)


def update_topics_views(channel: str, stats: dict[str, dict]) -> None:
    """更新选题数据库中的播放量"""
    from db import get_db
    get_db().update_topic_views(channel, stats)


# ──────────────────────────── 每日报告 ────────────────────────────

def run_daily_report(channel: str, config: dict, use_mock: bool = False) -> dict:
    """执行每日数据追踪"""
    topics = load_topics(channel)
    published = [t for t in topics if t.get("video_id") and t.get("status") == "published"]

    if not published:
        console.print("[yellow]没有已发布的视频，跳过数据拉取[/yellow]")
        return {}

    video_ids = [t["video_id"] for t in published]
    console.print(f"[cyan]📊 拉取 {len(video_ids)} 个视频的数据...[/cyan]")

    if use_mock:
        # 模拟数据（用于测试）
        import random
        stats = {
            vid: {
                "title": next((t["topic"] for t in published if t["video_id"] == vid), vid),
                "published_at": "2026-01-01",
                "views": random.randint(100, 50000),
                "likes": random.randint(10, 2000),
                "comments": random.randint(0, 200),
                "fetched_at": datetime.now().strftime("%Y-%m-%d"),
            }
            for vid in video_ids
        }
    else:
        youtube = get_youtube_service(channel, config)
        stats = fetch_video_stats(youtube, video_ids)
        # Analytics 报表：CTR/平均观看时长，拿不到就留空，不影响主流程
        analytics = get_analytics_service(channel, config)
        engagement = fetch_engagement_stats(analytics, video_ids)
        for vid, metrics in engagement.items():
            if vid in stats:
                stats[vid].update(metrics)

    if not stats:
        console.print("[yellow]未获取到数据[/yellow]")
        return {}

    # 显示结果表格
    table = Table(title=f"📊 {channel} 每日数据快照 - {datetime.now().strftime('%Y-%m-%d')}", show_lines=True)
    table.add_column("视频标题", min_width=25)
    table.add_column("发布日期", width=12)
    table.add_column("播放量", justify="right", width=10)
    table.add_column("点赞", justify="right", width=8)
    table.add_column("留言", justify="right", width=8)
    table.add_column("平均观看", justify="right", width=10)
    table.add_column("观看比例", justify="right", width=10)

    for vid_id, s in sorted(stats.items(), key=lambda x: x[1]["views"], reverse=True):
        views = s["views"]
        views_color = "bold red" if views >= 100000 else "green" if views >= 10000 else "white"
        avg_sec = s.get("avg_view_sec")
        avg_str = f"{avg_sec // 60}:{avg_sec % 60:02d}" if avg_sec is not None else "—"
        avg_pct = s.get("avg_view_pct")
        pct_str = f"{avg_pct}%" if avg_pct is not None else "—"
        table.add_row(
            s["title"][:30],
            s["published_at"],
            f"[{views_color}]{views:,}[/{views_color}]",
            f"{s['likes']:,}",
            f"{s['comments']:,}",
            avg_str,
            pct_str,
        )

    console.print(table)

    # 爆款检测
    viral = detect_viral_videos(stats, config)
    if viral:
        console.print(f"\n[bold yellow]🔥 发现 {len(viral)} 个爆款视频！[/bold yellow]")
        for v in viral:
            console.print(f"  ✦ [{v['title'][:40]}] — {v['views']:,} 次播放")

    # 保存快照
    analytics_data = load_analytics_data(channel)
    snapshot = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "channel": channel,
        "videos": stats,
    }
    analytics_data.setdefault("snapshots", [])
    # 避免同日重复追加
    today = datetime.now().strftime("%Y-%m-%d")
    analytics_data["snapshots"] = [s for s in analytics_data["snapshots"] if s.get("date") != today]
    analytics_data["snapshots"].append(snapshot)
    save_analytics_data(channel, analytics_data)

    # 同步更新选题数据库播放量
    update_topics_views(channel, stats)

    console.print(f"\n[green]✓ 每日数据已保存[/green]")
    return stats


# ──────────────────────────── 周报生成 ────────────────────────────

def generate_weekly_report(channel: str, config: dict) -> Path:
    """汇总最近7天数据，生成 Markdown 周报"""
    analytics_data = load_analytics_data(channel)
    snapshots = analytics_data.get("snapshots", [])

    if not snapshots:
        console.print("[yellow]没有历史数据，请先运行每日报告[/yellow]")
        return None

    # 取最近7天的快照
    cutoff = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    weekly_snapshots = [s for s in snapshots if s.get("date", "") >= cutoff]

    if not weekly_snapshots:
        weekly_snapshots = snapshots[-7:]  # 取最后7条

    # 汇总各视频的最新数据
    latest_stats: dict[str, dict] = {}
    earliest_stats: dict[str, dict] = {}

    for snap in sorted(weekly_snapshots, key=lambda s: s.get("date", "")):
        for vid_id, data in snap.get("videos", {}).items():
            if vid_id not in earliest_stats:
                earliest_stats[vid_id] = data.copy()
            latest_stats[vid_id] = data.copy()

    # 计算本周增量
    weekly_delta: dict[str, int] = {}
    for vid_id in latest_stats:
        latest_v = latest_stats[vid_id].get("views", 0)
        earliest_v = earliest_stats.get(vid_id, {}).get("views", 0)
        weekly_delta[vid_id] = latest_v - earliest_v

    total_weekly_views = sum(weekly_delta.values())
    top_video = max(latest_stats.items(), key=lambda x: x[1].get("views", 0), default=(None, {}))

    # 生成 Markdown
    today = datetime.now().strftime("%Y-%m-%d")
    week_start = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    channel_name = config.get("channel", {}).get("name", channel)

    lines = [
        f"# {channel_name} 周报",
        f"**统计周期**: {week_start} ~ {today}",
        f"**生成时间**: {today}",
        "",
        "---",
        "",
        "## 📊 本周汇总",
        "",
        f"| 指标 | 数值 |",
        f"|------|------|",
        f"| 本周新增播放量 | {total_weekly_views:,} |",
        f"| 追踪视频数量 | {len(latest_stats)} |",
        f"| 最佳视频 | {top_video[1].get('title', 'N/A')[:30]} |",
        f"| 最佳视频播放 | {top_video[1].get('views', 0):,} |",
        "",
        "---",
        "",
        "## 🎥 各视频数据",
        "",
        "| 标题 | 总播放量 | 本周新增 | 点赞 | 留言 | 平均观看 | 观看比例 |",
        "|------|----------|----------|------|------|----------|----------|",
    ]

    for vid_id, s in sorted(latest_stats.items(), key=lambda x: x[1].get("views", 0), reverse=True):
        delta = weekly_delta.get(vid_id, 0)
        delta_str = f"+{delta:,}" if delta >= 0 else f"{delta:,}"
        avg_sec = s.get("avg_view_sec")
        avg_str = f"{avg_sec // 60}:{avg_sec % 60:02d}" if avg_sec is not None else "—"
        avg_pct = s.get("avg_view_pct")
        pct_str = f"{avg_pct}%" if avg_pct is not None else "—"
        lines.append(
            f"| {s.get('title', '')[:25]} | {s.get('views', 0):,} | {delta_str} | "
            f"{s.get('likes', 0):,} | {s.get('comments', 0):,} | {avg_str} | {pct_str} |"
        )

    lines += [
        "",
        "---",
        "",
        "## 🔥 爆款视频",
        "",
    ]

    threshold = config.get("analytics", {}).get("alert_viral_threshold", 10000)
    viral_videos = [(vid, s) for vid, s in latest_stats.items() if s.get("views", 0) >= threshold]
    if viral_videos:
        for vid_id, s in sorted(viral_videos, key=lambda x: x[1]["views"], reverse=True):
            lines.append(f"- **{s.get('title', '')[:40]}** — {s.get('views', 0):,} 次播放 🔥")
    else:
        lines.append(f"本周暂无播放量超过 {threshold:,} 的爆款视频")

    lines += [
        "",
        "---",
        "",
        "*本报告由 analytics.py 自动生成*",
    ]

    # 保存
    weekly_dir = ROOT / "channels" / channel / "analytics" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)
    report_path = weekly_dir / f"week_{today}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    console.print(f"\n[bold green]✓ 周报已生成: {report_path}[/bold green]")

    # 打印摘要
    console.print(f"\n[bold]📈 周报摘要[/bold]")
    console.print(f"  本周新增播放: [bold]{total_weekly_views:,}[/bold]")
    if top_video[0]:
        console.print(f"  最佳视频: [bold]{top_video[1].get('title', '')[:40]}[/bold] ({top_video[1].get('views', 0):,}次)")

    return report_path


# ──────────────────────────── 主入口 ────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="YouTube 数据追踪与周报生成")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument(
        "--report", "-r",
        choices=["daily", "weekly"],
        default="daily",
        help="报告类型: daily(每日快照) / weekly(周报)",
    )
    parser.add_argument("--mock", action="store_true", help="使用模拟数据（不调用 YouTube API，用于测试）")
    args = parser.parse_args()

    config = load_config(args.channel)
    console.print(f"\n[bold cyan]📊 频道数据分析: {config.get('channel', {}).get('name', args.channel)}[/bold cyan]")

    if args.report == "daily":
        run_daily_report(args.channel, config, use_mock=args.mock)
    elif args.report == "weekly":
        # 先拉取今日数据再生成周报
        run_daily_report(args.channel, config, use_mock=args.mock)
        generate_weekly_report(args.channel, config)


if __name__ == "__main__":
    main()
