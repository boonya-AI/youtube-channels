from __future__ import annotations

"""
YouTube 上传器 - 通过 YouTube Data API v3 自动上传视频
支持 OAuth2 授权、SEO 元数据设置、排期发布

用法:
  python pipeline/upload.py --channel science-life --topic-id 001
  python pipeline/upload.py --channel science-life --topic-id 001 --schedule  # 排期发布
"""

import argparse
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console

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


def load_topic(channel: str, topic_id: str) -> dict:
    """从数据库获取选题"""
    from db import get_db
    topic = get_db().get_topic(channel, topic_id)
    if not topic:
        raise ValueError(f"选题 ID {topic_id} 不存在")
    return topic
    raise ValueError(f"选题 ID {topic_id} 不存在")


def find_script_file(channel: str, topic_id: str) -> Path:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    matches = list(scripts_dir.glob(f"{topic_id}_*.md"))
    if not matches:
        raise FileNotFoundError(f"找不到选题 {topic_id} 的脚本文件")
    return matches[0]


def get_video_path(channel: str, topic_id: str) -> Path:
    video_path = ROOT / "channels" / channel / "videos" / f"{topic_id}.mp4"
    if not video_path.exists():
        raise FileNotFoundError(f"找不到视频文件 {video_path}，请先运行 compose_video.py")
    return video_path


def get_thumbnail_path(channel: str, topic_id: str) -> Path | None:
    """获取上传封面：优先用 Thumbnail Generator 人工选中的封面，fallback 到旧帧提取封面"""
    # 1) 独立缩略图模块（人工选择后）
    try:
        from thumbnail_generator import get_selected_path
        selected = get_selected_path(channel, topic_id)
        if selected:
            return Path(selected)
    except Exception:
        pass
    # 2) 旧方案：compose_video 提取的视频帧封面
    thumb_path = ROOT / "channels" / channel / "videos" / f"{topic_id}_thumb.jpg"
    return thumb_path if thumb_path.exists() else None


# ──────────────────────────── 脚本元数据解析 ────────────────────────────

def parse_script_metadata(script_content: str, config: dict, topic: dict) -> dict:
    """
    从脚本文件中解析标题、YouTube 描述和标签
    脚本格式（来自 generate_script.py）：
      ### Part 1: 优化后的标题（3个备选）
      1. [标题1]
      2. [标题2]
      3. [标题3]
      ### Part 3: YouTube 描述
      ...
      ### Part 4: 标签
      tag1, tag2, ...
    """
    # ── 解析标题 ──
    title = topic.get("topic", "")  # 默认使用选题名
    title_match = re.search(r"### Part 1[^\n]*\n(.*?)###", script_content, re.DOTALL)
    if title_match:
        title_block = title_match.group(1).strip()
        first_line = re.search(r"^\d+\.\s*(.+)", title_block, re.MULTILINE)
        if first_line:
            title = first_line.group(1).strip().strip("[]")

    # 截断到 YouTube 标题限制（100字符）
    title = title[:100]

    # ── 解析描述 ──
    description = ""
    desc_match = re.search(r"### Part 3[^\n]*\n```\n?(.*?)```", script_content, re.DOTALL)
    if desc_match:
        description = desc_match.group(1).strip()
    else:
        # 尝试不带代码块的格式
        desc_match2 = re.search(r"### Part 3[^\n]*\n(.*?)### Part 4", script_content, re.DOTALL)
        if desc_match2:
            description = desc_match2.group(1).strip()

    # 追加频道固定尾部
    footer = config.get("seo", {}).get("description_footer", "")
    if footer:
        description = description.rstrip() + "\n" + footer

    # 截断到 YouTube 描述限制（5000字符）
    description = description[:5000]

    # ── 解析标签 ──
    tags = list(config.get("seo", {}).get("default_tags", []))
    tag_match = re.search(r"### Part 4[^\n]*\n```\n?(.*?)```", script_content, re.DOTALL)
    if tag_match:
        raw_tags = tag_match.group(1).strip()
        extra_tags = [t.strip() for t in re.split(r"[,，\n]", raw_tags) if t.strip()]
        tags.extend(extra_tags)

    # 去重 + 关键词也加进来
    seen = set()
    unique_tags = []
    for t in tags + topic.get("keywords", []):
        if t and t not in seen:
            seen.add(t)
            unique_tags.append(t)

    # YouTube 最多 500 字符标签
    tags_trimmed = []
    chars = 0
    for t in unique_tags[:20]:
        chars += len(t) + 1
        if chars > 490:
            break
        tags_trimmed.append(t)

    return {"title": title, "description": description, "tags": tags_trimmed}


# ──────────────────────────── OAuth2 授权 ────────────────────────────

def get_youtube_service(channel: str, config: dict):
    """获取 YouTube API 服务，自动处理 OAuth2 授权和 token 刷新"""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        console.print(
            "[red]❌ 缺少 Google API 依赖，请运行：\n"
            "  pip install google-api-python-client google-auth-oauthlib[/red]"
        )
        sys.exit(1)

    SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
              "https://www.googleapis.com/auth/youtube.readonly",
              "https://www.googleapis.com/auth/yt-analytics.readonly"]

    channel_dir = ROOT / "channels" / channel
    credentials_file = channel_dir / config.get("channel", {}).get("credentials_file", "credentials.json")
    token_file = channel_dir / "token.json"

    if not credentials_file.exists():
        console.print(
            f"[red]❌ 找不到 OAuth2 凭据文件: {credentials_file}\n"
            "请从 Google Cloud Console 下载 OAuth2 客户端凭据文件，\n"
            "保存为 channels/{channel}/credentials.json[/red]"
        )
        sys.exit(1)

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            console.print("[dim]刷新 OAuth2 token...[/dim]")
            creds.refresh(Request())
        else:
            console.print("[cyan]首次授权：将打开浏览器进行 Google 账号授权...[/cyan]")
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_file, "w") as f:
            f.write(creds.to_json())
        console.print(f"[green]✓ Token 已保存: {token_file}[/green]")

    return build("youtube", "v3", credentials=creds)


# ──────────────────────────── 计算排期时间 ────────────────────────────

def calculate_publish_time(config: dict) -> str | None:
    """根据 config 计算下一个发布时间（ISO 8601 UTC 格式）"""
    content_cfg = config.get("content", {})
    if content_cfg.get("upload_frequency") not in ("daily", "every_2_days", "weekly"):
        return None

    upload_time_str = content_cfg.get("upload_time", "08:00")
    timezone_str = content_cfg.get("timezone", "Asia/Taipei")
    frequency = content_cfg.get("upload_frequency", "daily")

    try:
        import pytz
        tz = pytz.timezone(timezone_str)
    except Exception:
        import zoneinfo
        try:
            tz = zoneinfo.ZoneInfo(timezone_str)
        except Exception:
            return None

    now_local = datetime.now(tz)
    h, m = map(int, upload_time_str.split(":"))

    if frequency == "daily":
        delta_days = 1
    elif frequency == "every_2_days":
        delta_days = 2
    elif frequency == "weekly":
        delta_days = 7
    else:
        delta_days = 1

    target = now_local.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=delta_days)
    # 转换为 UTC ISO 8601
    try:
        import pytz as _pytz
        target_utc = target.astimezone(_pytz.UTC)
    except Exception:
        from datetime import timezone as _tz
        target_utc = target.astimezone(_tz.utc)
    return target_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


# ──────────────────────────── 上传视频 ────────────────────────────

def upload_to_youtube(
    youtube,
    video_path: Path,
    thumbnail_path: Path | None,
    metadata: dict,
    schedule_time: str | None = None,
    category_id: str = "27",  # 27=Education
) -> str:
    """上传视频到 YouTube，返回 video_id"""
    try:
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        console.print("[red]缺少 google-api-python-client[/red]")
        sys.exit(1)

    status_privacy = "private" if schedule_time else "public"
    body = {
        "snippet": {
            "title": metadata["title"],
            "description": metadata["description"],
            "tags": metadata["tags"],
            "categoryId": category_id,
            "defaultLanguage": "zh-TW",
            "defaultAudioLanguage": "zh-TW",
        },
        "status": {
            "privacyStatus": status_privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    if schedule_time:
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = schedule_time
        console.print(f"[cyan]📅 排期发布时间: {schedule_time}[/cyan]")

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        resumable=True,
        chunksize=1024 * 1024 * 5,  # 5MB 块
    )

    console.print(f"[cyan]⬆️  开始上传: {video_path.name} ({video_path.stat().st_size / 1024 / 1024:.1f} MB)[/cyan]")

    request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)

    response = None
    from rich.progress import Progress, BarColumn, TextColumn, TransferSpeedColumn, TimeRemainingColumn
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.percentage:>3.0f}%"),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("上传中...", total=video_path.stat().st_size)
        while response is None:
            status, response = request.next_chunk()
            if status:
                progress.update(task, completed=int(status.resumable_progress))

    video_id = response["id"]
    console.print(f"[bold green]✓ 上传成功！Video ID: {video_id}[/bold green]")
    console.print(f"  链接: https://youtu.be/{video_id}")

    # 上传缩略图
    if thumbnail_path and thumbnail_path.exists():
        try:
            from googleapiclient.http import MediaFileUpload as MFU
            thumb_media = MFU(str(thumbnail_path), mimetype="image/jpeg")
            youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
            console.print(f"[green]✓ 缩略图已上传[/green]")
        except Exception as e:
            console.print(f"[yellow]缩略图上传失败（不影响主流程）: {e}[/yellow]")

    return video_id


# ──────────────────────────── 状态更新 ────────────────────────────

def update_topic_after_upload(channel: str, topic_id: str, video_id: str) -> None:
    """上传后更新选题状态为 published"""
    from db import get_db
    get_db().update_topic_after_upload(channel, topic_id, video_id)
    console.print(f"[dim]选题状态已更新: scheduled → published (video_id: {video_id})[/dim]")


# ──────────────────────────── 主流程 ────────────────────────────

def run_upload(channel: str, topic_id: str, config: dict, schedule: bool = False,
               no_update_status: bool = False, force: bool = False,
               scheduled_at: str = "", schedule_id: int = 0,
               dry_run: bool = False) -> str:
    """核心函数：上传视频，返回 video_id。已上传时会幂等跳过，避免重复上传。

    S3-3：scheduled_at 显式指定发布时间（ISO 8601），优先于 config 计算值；
    schedule_id 为 publish_schedule 记录 id，上传成功后回写 status/video_id。
    发布闸门：dry_run=True 只预演不调 API；真实上传必须先通过 assert_publish_allowed()。
    """
    from publish_guard import (assert_publish_allowed, preflight,
                               record_upload_quota, PublishBlocked)

    topic = load_topic(channel, topic_id)

    # ── 幂等检查：已上传则直接复用，防止失败重跑造成重复视频 ──
    existing_video_id = (topic.get("video_id") or "").strip()
    if existing_video_id and not force:
        url = f"https://youtu.be/{existing_video_id}"
        console.print(f"\n[yellow]⏭  该选题已上传过，跳过以避免重复视频[/yellow]")
        console.print(f"[dim]   video_id: {existing_video_id}  {url}[/dim]")
        console.print(f"[dim]   如需强制重新上传，加 --force[/dim]")
        return existing_video_id

    video_path = get_video_path(channel, topic_id)
    thumbnail_path = get_thumbnail_path(channel, topic_id)
    script_file = find_script_file(channel, topic_id)
    script_content = script_file.read_text(encoding="utf-8")

    console.print(f"\n[bold cyan]⬆️  准备上传: {topic['topic']}[/bold cyan]")

    # 解析 SEO 元数据
    metadata = parse_script_metadata(script_content, config, topic)
    console.print(f"[dim]标题: {metadata['title']}[/dim]")
    console.print(f"[dim]标签: {', '.join(metadata['tags'][:5])}...[/dim]")

    # 计算排期时间：显式 scheduled_at 优先，其次 config 计算，兼容旧 --schedule
    if scheduled_at:
        schedule_time = scheduled_at
        console.print(f"[cyan]📅 使用排期表指定时间: {schedule_time}[/cyan]")
    elif schedule:
        schedule_time = calculate_publish_time(config)
    else:
        schedule_time = None

    # ── 发布闸门：真实上传必须显式开启平台总开关 ──
    assert_publish_allowed(dry_run=dry_run)

    if dry_run:
        pf = preflight(channel, topic_id, scheduled_at=schedule_time or "",
                       schedule=bool(schedule_time))
        console.print("\n[bold cyan]DRY-RUN 预演（不会调用 YouTube API）[/bold cyan]")
        console.print(f"  选题: {pf['topic'] or topic_id}  |  状态: {pf['topic_status']}")
        console.print(f"  隐私: {pf['would_privacy']}")
        console.print(f"  配额消耗: {pf['would_cost_units']} units（今日剩余 {pf['quota']['remaining']}）")
        console.print(f"  目标频道由: {pf['target']['decided_by']}")
        for c in pf["checks"]:
            mark = "[green]✓[/green]" if c["ok"] else "[red]✗[/red]"
            console.print(f"  {mark} {c['name']}")
        for w in pf["warnings"]:
            console.print(f"  [yellow]! {w}[/yellow]")
        console.print("[dim]预演结束，未上传、未写状态[/dim]")
        return ""

    # 获取 YouTube API 服务
    youtube = get_youtube_service(channel, config)

    # 上传
    video_id = upload_to_youtube(youtube, video_path, thumbnail_path, metadata, schedule_time)

    # 配额记账（videos.insert ≈1600，thumbnails.set ≈50）
    try:
        record_upload_quota(channel, video_id, bool(thumbnail_path and thumbnail_path.exists()))
    except Exception as e:
        console.print(f"[yellow]配额记账失败（不影响上传）: {e}[/yellow]")

    if not no_update_status:
        update_topic_after_upload(channel, topic_id, video_id)

    # S3-3：回写排期记录（无论 status 更新与否，排期都要闭环）
    if schedule_id:
        try:
            from db import get_db
            get_db().update_schedule(
                schedule_id,
                status="published",
                video_id=video_id,
                published_at=__import__("datetime").datetime.now().isoformat(),
            )
            console.print(f"[dim]排期记录 #{schedule_id} 已回写为 published[/dim]")
        except Exception as e:
            console.print(f"[yellow]排期回写失败（不影响上传）: {e}[/yellow]")

    console.print("\n[dim]下一步: 运行 analytics.py 追踪视频数据[/dim]")
    return video_id


def main():
    parser = argparse.ArgumentParser(description="YouTube 视频上传器")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", required=True, help="选题 ID")
    parser.add_argument("--schedule", action="store_true", help="根据 config 设置排期发布时间")
    parser.add_argument("--no-update-status", action="store_true", help="上传后不更新选题状态")
    parser.add_argument("--force", action="store_true", help="即使已上传也强制重新上传（会产生重复视频）")
    parser.add_argument("--dry-run", action="store_true", help="只做上传预检与预演，绝不调用 YouTube API")
    args = parser.parse_args()

    config = load_config(args.channel)
    run_upload(args.channel, args.topic_id.zfill(3), config, args.schedule,
               args.no_update_status, args.force, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
