from __future__ import annotations

"""
一键验证 YouTube 授权 + 拉取频道/视频数据（对应操作清单第 11 步）

用法:
  python pipeline/verify_youtube.py --channel science-life          # 真实验证（需已完成授权）
  python pipeline/verify_youtube.py --channel science-life --mock   # 模拟演示（无需凭据）

说明:
  - YouTube Data API v3: 订阅数、总观看、视频数、单条视频的播放/点赞/评论
  - YouTube Analytics API: 点击率(CTR)、平均观看时长、平均观看百分比（近 28 天）
  - 报表数据拿不到时自动留空(显示 —)，不报错、不中断主流程
"""
import argparse
import sys
import io
from datetime import datetime, timedelta
from pathlib import Path

if sys.platform == "win32":
    if getattr(sys.stdout, "encoding", "") != "utf-8":
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()
console = Console()
ROOT = Path(__file__).parent.parent

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def load_config(channel: str) -> dict:
    p = ROOT / "channels" / channel / "config.yaml"
    if not p.exists():
        p = ROOT / "template" / "config.yaml"
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def verify_token(channel: str, config: dict):
    """检查凭据文件 + token 有效性, 返回 (ok, youtube_service_or_None, analytics_service_or_None)"""
    ch_dir = ROOT / "channels" / channel
    creds_file = ch_dir / config.get("channel", {}).get("credentials_file", "credentials.json")
    token_file = ch_dir / "token.json"

    console.print("[bold]步骤 1/3  检查 OAuth 凭据[/bold]")
    if not creds_file.exists():
        console.print(f"[red]  ✗ 缺少 credentials.json: {creds_file}[/red]")
        console.print("[yellow]    请先按操作清单第 1-5 步在 Google Cloud 创建并下载凭据[/yellow]")
        return False, None, None
    console.print(f"[green]  ✓ credentials.json 已就位[/green]")

    if not token_file.exists():
        console.print(f"[red]  ✗ 缺少 token.json: {token_file}[/red]")
        console.print("[yellow]    请在 Web 设置页完成授权(清单第 6-10 步)[/yellow]")
        return False, None, None
    console.print(f"[green]  ✓ token.json 已就位[/green]")

    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        console.print("[red]  ✗ 缺少 Google API 依赖, 请在项目虚拟环境中安装:[/red]")
        console.print("[yellow]    .venv\\Scripts\\python.exe -m pip install -r requirements.txt[/yellow]")
        console.print("[yellow]    pip install google-api-python-client google-auth-oauthlib[/yellow]")
        return False, None, None

    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if creds and creds.valid:
        console.print("[green]  ✓ token 有效[/green]")
    elif creds and creds.expired and creds.refresh_token:
        console.print("[yellow]  ⟳ token 已过期, 正在自动刷新...[/yellow]")
        try:
            creds.refresh(Request())
            with open(token_file, "w") as f:
                f.write(creds.to_json())
            console.print("[green]  ✓ token 刷新成功并已保存[/green]")
        except Exception as e:
            console.print(f"[red]  ✗ token 刷新失败: {e}[/red]")
            console.print("[yellow]    请重新授权(清掉 token.json 后走一遍 Web 授权)[/yellow]")
            return False, None, None
    else:
        console.print("[red]  ✗ token 无效且无法刷新, 请重新授权[/red]")
        return False, None, None

    youtube = build("youtube", "v3", credentials=creds)
    analytics = None
    try:
        analytics = build("youtubeAnalytics", "v2", credentials=creds)
    except Exception:
        pass  # Analytics 服务构建失败不影响主流程
    return True, youtube, analytics


def fetch_channel(youtube) -> dict:
    resp = youtube.channels().list(part="snippet,statistics", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        return {}
    it = items[0]
    s = it.get("statistics", {})
    return {
        "title": it.get("snippet", {}).get("title", ""),
        "channel_id": it.get("id", ""),
        "subscribers": int(s.get("subscriberCount", 0)),
        "total_views": int(s.get("viewCount", 0)),
        "video_count": int(s.get("videoCount", 0)),
    }


def fetch_videos(youtube, channel: str) -> dict[str, dict]:
    """优先取数据库里已发布视频, 为空则从频道最近视频取"""
    video_ids: list[str] = []
    try:
        sys.path.insert(0, str(ROOT / "pipeline"))
        from db import get_db
        for t in get_db().list_topics(channel):
            if t.get("status") == "published" and t.get("video_id"):
                video_ids.append(t["video_id"])
    except Exception:
        pass

    if not video_ids:
        console.print("[dim]  数据库暂无已发布视频, 改从频道最近上传抓取...[/dim]")
        try:
            resp = youtube.search().list(part="id", forMine=True, maxResults=10, type="video").execute()
            video_ids = [i["id"]["videoId"] for i in resp.get("items", [])]
        except Exception as e:
            console.print(f"[yellow]  抓取最近视频失败: {e}[/yellow]")

    if not video_ids:
        return {}

    stats: dict[str, dict] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        try:
            resp = youtube.videos().list(part="snippet,statistics", id=",".join(batch)).execute()
            for it in resp.get("items", []):
                s = it.get("statistics", {})
                stats[it["id"]] = {
                    "title": it.get("snippet", {}).get("title", "")[:34],
                    "views": int(s.get("viewCount", 0)),
                    "likes": int(s.get("likeCount", 0)),
                    "comments": int(s.get("commentCount", 0)),
                }
        except Exception as e:
            console.print(f"[yellow]  拉取视频数据失败: {e}[/yellow]")
    return stats


def fetch_engagement(analytics, video_ids: list[str]) -> dict[str, dict]:
    """按视频拉 CTR/平均观看时长, 拿不到返回空, 不抛异常"""
    if not analytics or not video_ids:
        return {}
    end = datetime.now().date() - timedelta(days=2)  # Analytics 数据延迟, end 前推 2 天
    result: dict[str, dict] = {}
    try:
        resp = analytics.reports().query(
            ids="channel==MINE",
            startDate="2020-01-01",  # 长区间兜底, 短区间在稀疏数据下会被判 not supported
            endDate=end.isoformat(),
            metrics="views,averageViewDuration,averageViewPercentage,estimatedMinutesWatched",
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
            def _n(key, cast=float):
                v = d.get(key)
                if v in (None, ""):
                    return None
                try:
                    return cast(v)
                except (ValueError, TypeError):
                    return None
            sec = _n("averageViewDuration", int)
            result[vid] = {
                "ctr": None,  # API 不支持 impressions 指标, CTR 留空
                "avg_view_sec": sec,
                "avg_view_pct": round(_n("averageViewPercentage"), 1) if _n("averageViewPercentage") is not None else None,
                "watch_minutes": _n("estimatedMinutesWatched", int),
            }
    except Exception as e:
        console.print(f"[yellow]  ⚠ Analytics 报表拉取失败, 相关字段留空: {e}[/yellow]")
    return result


def print_report(ch: dict, videos: dict[str, dict], mock: bool = False):
    tag = " [yellow](模擬數據)[/yellow]" if mock else ""
    console.print(f"\n[bold cyan]步骤 3/3  频道数据{tag}[/bold cyan]")
    if not ch:
        console.print("[yellow]  未获取到频道数据[/yellow]")
        return
    console.print(f"  频道: [bold]{ch['title']}[/bold]  (ID: {ch['channel_id']})")
    console.print(f"  订阅数: [bold]{ch['subscribers']:,}[/bold]   "
                  f"总观看: [bold]{ch['total_views']:,}[/bold]   "
                  f"视频数: {ch['video_count']}")

    if not videos:
        console.print("[yellow]  暂无视频数据[/yellow]")
        return
    table = Table(title="视频数据", show_lines=True)
    table.add_column("标题", min_width=20)
    table.add_column("播放", justify="right")
    table.add_column("点赞", justify="right")
    table.add_column("评论", justify="right")
    table.add_column("平均观看", justify="right")
    table.add_column("观看比例", justify="right")
    for vid, s in sorted(videos.items(), key=lambda x: x[1]["views"], reverse=True):
        sec = s.get("avg_view_sec")
        sec_str = f"{sec // 60}:{sec % 60:02d}" if sec is not None else "—"
        pct = s.get("avg_view_pct")
        pct_str = f"{pct}%" if pct is not None else "—"
        table.add_row(s["title"], f"{s['views']:,}", f"{s['likes']:,}",
                      f"{s['comments']:,}", sec_str, pct_str)
    console.print(table)

    has_engagement = any(s.get("avg_view_sec") is not None or s.get("avg_view_pct") is not None
                         for s in videos.values())
    if has_engagement:
        console.print("\n[dim]平均观看/观看比例来自 YouTube Analytics API（全周期）；破折号表示数据暂不可用[/dim]")
    else:
        console.print("\n[dim]Analytics 数据暂不可用，已留空；不影响播放/点赞/评论数据[/dim]")
    console.print("[dim]注: CTR(点击率) 需 impressions 指标，该 API 不支持，暂无法获取[/dim]")


def mock_report():
    console.print("[bold yellow]=== 模拟模式: 以下数字均为虚构, 仅演示输出样式 ===[/bold yellow]\n")
    console.print("[green]  ✓ credentials.json 已就位 (模拟)[/green]")
    console.print("[green]  ✓ token.json 已就位 (模拟)[/green]")
    console.print("[green]  ✓ token 有效 (模拟)[/green]")
    print_report(
        {"title": "科學的人生", "channel_id": "UCxxxxxxxx", "subscribers": 12340,
         "total_views": 456789, "video_count": 12},
        {"v1": {"title": "為什麼睡覺時會突然抖一下", "views": 52300, "likes": 2100, "comments": 180},
         "v2": {"title": "為什麼打哈欠會傳染", "views": 18700, "likes": 760, "comments": 55},
         "v3": {"title": "為什麼貓從高處摔下來能著地", "views": 8900, "likes": 320, "comments": 21}},
        mock=True,
    )


def main():
    ap = argparse.ArgumentParser(description="验证 YouTube 授权 + 拉取数据")
    ap.add_argument("--channel", "-c", default="science-life")
    ap.add_argument("--mock", action="store_true", help="模拟演示, 无需真实凭据")
    args = ap.parse_args()

    console.print(f"[bold cyan]YouTube 授权验证 + 数据拉取 — {args.channel}[/bold cyan]")
    console.print(f"[dim]时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/dim]\n")

    if args.mock:
        mock_report()
        return

    config = load_config(args.channel)
    ok, youtube, analytics = verify_token(args.channel, config)
    if not ok:
        console.print("\n[red]验证失败: 凭据未就绪, 无法拉数据。请先完成操作清单第 1-10 步。[/red]")
        sys.exit(1)

    console.print("\n[bold]步骤 2/3  拉取频道数据[/bold]")
    ch = fetch_channel(youtube)
    videos = fetch_videos(youtube, args.channel)
    engagement = fetch_engagement(analytics, list(videos.keys()))
    for vid, metrics in engagement.items():
        if vid in videos:
            videos[vid].update(metrics)
    print_report(ch, videos)


if __name__ == "__main__":
    main()
