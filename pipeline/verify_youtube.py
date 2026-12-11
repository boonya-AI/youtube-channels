from __future__ import annotations

"""
一键验证 YouTube 授权 + 拉取频道/视频数据（对应操作清单第 11 步）

用法:
  python pipeline/verify_youtube.py --channel science-life          # 真实验证（需已完成授权）
  python pipeline/verify_youtube.py --channel science-life --mock   # 模拟演示（无需凭据）

说明:
  - 用 YouTube Data API v3 能拿到: 订阅数、总观看、视频数、单条视频的播放/点赞/评论
  - 拿不到: 点击率(CTR)、平均观看时长、留存曲线 —— 这些需要 YouTube Analytics API 的 report 接口,
    当前项目虽然申请了 yt-analytics.readonly scope, 但代码未调用该接口。
"""
import argparse
import sys
import io
from datetime import datetime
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
    """检查凭据文件 + token 有效性, 返回 (ok, youtube_service_or_None)"""
    ch_dir = ROOT / "channels" / channel
    creds_file = ch_dir / config.get("channel", {}).get("credentials_file", "credentials.json")
    token_file = ch_dir / "token.json"

    console.print("[bold]步骤 1/3  检查 OAuth 凭据[/bold]")
    if not creds_file.exists():
        console.print(f"[red]  ✗ 缺少 credentials.json: {creds_file}[/red]")
        console.print("[yellow]    请先按操作清单第 1-5 步在 Google Cloud 创建并下载凭据[/yellow]")
        return False, None
    console.print(f"[green]  ✓ credentials.json 已就位[/green]")

    if not token_file.exists():
        console.print(f"[red]  ✗ 缺少 token.json: {token_file}[/red]")
        console.print("[yellow]    请在 Web 设置页完成授权(清单第 6-10 步)[/yellow]")
        return False, None
    console.print(f"[green]  ✓ token.json 已就位[/green]")

    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        console.print("[red]  ✗ 缺少 Google API 依赖, 请在项目虚拟环境中安装:[/red]")
        console.print("[yellow]    .venv\\Scripts\\python.exe -m pip install -r requirements.txt[/yellow]")
        console.print("[yellow]    pip install google-api-python-client google-auth-oauthlib[/yellow]")
        return False, None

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
            return False, None
    else:
        console.print("[red]  ✗ token 无效且无法刷新, 请重新授权[/red]")
        return False, None

    youtube = build("youtube", "v3", credentials=creds)
    return True, youtube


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
    for vid, s in sorted(videos.items(), key=lambda x: x[1]["views"], reverse=True):
        table.add_row(s["title"], f"{s['views']:,}", f"{s['likes']:,}", f"{s['comments']:,}")
    console.print(table)

    console.print("\n[dim]提示: 点击率/平均观看时长需 YouTube Analytics API 的 reports.query 接口, 当前代码未接入[/dim]")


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
    ok, youtube = verify_token(args.channel, config)
    if not ok:
        console.print("\n[red]验证失败: 凭据未就绪, 无法拉数据。请先完成操作清单第 1-10 步。[/red]")
        sys.exit(1)

    console.print("\n[bold]步骤 2/3  拉取频道数据[/bold]")
    ch = fetch_channel(youtube)
    videos = fetch_videos(youtube, args.channel)
    print_report(ch, videos)


if __name__ == "__main__":
    main()
