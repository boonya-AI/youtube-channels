"""
YouTube 频道管理器 - 从 YouTube API 同步频道列表

功能：
  1. 调用 YouTube Data API 获取用户管理的所有频道
  2. 自动创建缺失频道的配置文件（基于 template）
  3. 引导用户完成 OAuth 授权
  4. 列出本地已配置的频道及其授权状态

用法:
  python pipeline/sync_channels.py                    # 同步并列出所有频道
  python pipeline/sync_channels.py --list           # 仅列出频道
  python pipeline/sync_channels.py --setup           # 引导创建新频道配置
  python pipeline/sync_channels.py --auth science-life  # 为指定频道授权
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent
TEMPLATE_DIR = ROOT / "template"
CHANNELS_DIR = ROOT / "channels"


def get_youtube_service_for_sync(channel: str | None = None) -> "youtube":
    """
    获取 YouTube API 服务。
    如果指定 channel，优先使用该频道的 token。
    否则使用环境变量中的默认 OAuth 配置。
    """
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        console.print("[red]❌ 缺少 Google API 依赖，请运行：")
        console.print("  pip install google-api-python-client google-auth-oauthlib[/red]")
        sys.exit(1)

    SCOPES = [
        "https://www.googleapis.com/auth/youtube",
        "https://www.googleapis.com/auth/youtube.readonly",
    ]

    # 1. 优先使用指定频道的配置
    if channel:
        channel_dir = CHANNELS_DIR / channel
        if channel_dir.exists():
            credentials_file = channel_dir / "credentials.json"
            token_file = channel_dir / "token.json"

            if credentials_file.exists():
                creds = _load_or_refresh_creds(credentials_file, token_file, SCOPES)
                return build("youtube", "v3", credentials=creds)

    # 2. 尝试默认配置（第一个有 credentials.json 的频道）
    for channel_dir in CHANNELS_DIR.iterdir():
        if channel_dir.is_dir():
            creds_file = channel_dir / "credentials.json"
            token_file = channel_dir / "token.json"
            if creds_file.exists():
                creds = _load_or_refresh_creds(creds_file, token_file, SCOPES)
                return build("youtube", "v3", credentials=creds)

    console.print("[red]未找到任何已配置的频道凭据。[/red]")
    console.print("请先运行 --setup 创建频道配置，或确保 credentials.json 存在。")
    sys.exit(1)


def _load_or_refresh_creds(credentials_file, token_file, scopes):
    """加载或刷新 OAuth 凭据"""
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), scopes)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            console.print("[dim]刷新 OAuth token...[/dim]")
            creds.refresh(Request())
        else:
            console.print(f"[cyan]需要授权：将打开浏览器进行 Google 账号授权...[/cyan]")
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), scopes)
            creds = flow.run_local_server(port=0)

        with open(token_file, "w") as f:
            f.write(creds.to_json())
        console.print("[green]✓ 授权成功！[/green]")

    return creds


def list_youtube_channels() -> list[dict]:
    """
    调用 YouTube API 获取用户管理的所有频道。
    返回频道列表，每个频道包含: id, title, description, thumbnail, customUrl
    """
    youtube = get_youtube_service_for_sync()

    channels = []
    next_page_token = None

    console.print("[cyan]正在从 YouTube API 获取频道列表...[/cyan]")

    while True:
        request = youtube.channels().list(
            part="snippet,contentDetails,status",
            mine=True,
            maxResults=50,
            pageToken=next_page_token,
        )
        response = request.execute()

        for item in response.get("items", []):
            channel_info = {
                "channel_id": item["id"],
                "title": item["snippet"]["title"],
                "description": item["snippet"].get("description", ""),
                "thumbnail": item["snippet"]["thumbnails"]["default"]["url"],
                "custom_url": item["snippet"].get("customUrl", ""),
                "privacy_status": item["status"].get("privacyStatus", ""),
                "long_uploads_status": item["contentDetails"]["longUploadsStatus"],
            }
            channels.append(channel_info)

        next_page_token = response.get("nextPageToken")
        if not next_page_token:
            break

    return channels


def is_channel_configured(channel_id: str) -> bool:
    """检查频道是否已在本地配置（通过 channel_id）"""
    for ch_dir in CHANNELS_DIR.iterdir():
        if not ch_dir.is_dir():
            continue
        config_file = ch_dir / "config.yaml"
        if config_file.exists():
            try:
                with open(config_file, encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                if config.get("channel", {}).get("channel_id") == channel_id:
                    return True
            except Exception:
                pass
    return False


def get_configured_channels() -> list[dict]:
    """获取本地已配置的频道列表"""
    configured = []
    for ch_dir in CHANNELS_DIR.iterdir():
        if not ch_dir.is_dir():
            continue
        config_file = ch_dir / "config.yaml"
        if not config_file.exists():
            continue

        try:
            with open(config_file, encoding="utf-8") as f:
                config = yaml.safe_load(f)

            token_file = ch_dir / "token.json"
            has_auth = token_file.exists()

            # 尝试获取频道标题
            channel_name = config.get("channel", {}).get("name", ch_dir.name)
            channel_id = config.get("channel", {}).get("channel_id", "")

            configured.append({
                "directory": ch_dir.name,
                "name": channel_name,
                "channel_id": channel_id,
                "has_auth": has_auth,
                "language": config.get("channel", {}).get("language", "zh-TW"),
                "niche": config.get("channel", {}).get("niche", ""),
            })
        except Exception as e:
            console.print(f"[yellow]警告：读取 {ch_dir.name} 配置失败: {e}[/yellow]")

    return configured


def create_channel_config(youtube_channel: dict, directory_name: str) -> Path:
    """
    基于 template 创建新频道配置。
    返回创建的配置文件路径。
    """
    # 创建频道目录
    channel_dir = CHANNELS_DIR / directory_name
    channel_dir.mkdir(parents=True, exist_ok=True)

    # 读取模板
    template_config = TEMPLATE_DIR / "config.yaml"
    if not template_config.exists():
        console.print("[red]❌ 找不到模板配置文件: template/config.yaml[/red]")
        sys.exit(1)

    with open(template_config, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    # 填充频道信息
    config["channel"]["name"] = youtube_channel["title"]
    config["channel"]["handle"] = youtube_channel.get("custom_url", "")
    config["channel"]["channel_id"] = youtube_channel["channel_id"]

    # 根据频道标题猜测语言和赛道
    title = youtube_channel["title"].lower()
    if "科学" in title or "science" in title:
        config["channel"]["niche"] = "science-life"
        config["channel"]["language"] = "zh-TW"
    elif "心理" in title or "psychology" in title:
        config["channel"]["niche"] = "psychology"
        config["channel"]["language"] = "zh-TW"
    elif "歷史" in title or "history" in title:
        config["channel"]["niche"] = "history"
        config["channel"]["language"] = "zh-TW"
    elif "健康" in title or "health" in title:
        config["channel"]["niche"] = "health"
        config["channel"]["language"] = "zh-TW"
    else:
        config["channel"]["niche"] = "general"

    # 保存配置
    config_file = channel_dir / "config.yaml"
    with open(config_file, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    # 创建必要目录
    for subdir in ["scripts", "audio", "videos", "topics"]:
        (channel_dir / subdir).mkdir(exist_ok=True)

    console.print(f"[green]✓ 已创建频道配置: {config_file}[/green]")
    return config_file


def setup_channel_credentials(channel: str) -> None:
    """
    为指定频道设置 OAuth 凭据。
    引导用户下载 credentials.json 或从环境变量复制。
    """
    channel_dir = CHANNELS_DIR / channel
    if not channel_dir.exists():
        console.print(f"[red]❌ 频道目录不存在: {channel}[/red]")
        console.print("请先同步频道或使用 --setup 创建配置。")
        sys.exit(1)

    credentials_file = channel_dir / "credentials.json"
    token_file = channel_dir / "token.json"

    # 检查是否已有凭据
    if credentials_file.exists():
        console.print(f"[green]✓ 凭据文件已存在: {credentials_file}[/green]")

        if not token_file.exists():
            console.print("[cyan]开始 OAuth 授权...[/cyan]")
            creds = _oauth_authorize(channel_dir, credentials_file)
            with open(token_file, "w") as f:
                f.write(creds.to_json())
            console.print("[green]✓ 授权成功！[/green]")
        else:
            console.print("[dim]Token 已存在，如需重新授权请删除 token.json[/dim]")
        return

    # 检查环境变量中的凭据
    env_creds = os.environ.get("YOUTUBE_CLIENT_CONFIG", "")
    if env_creds:
        import json
        try:
            config = json.loads(env_creds)
            with open(credentials_file, "w") as f:
                json.dump(config, f, indent=2)
            console.print(f"[green]✓ 从环境变量写入凭据: {credentials_file}[/green]")

            console.print("[cyan]开始 OAuth 授权...[/cyan]")
            creds = _oauth_authorize(channel_dir, credentials_file)
            with open(token_file, "w") as f:
                f.write(creds.to_json())
            console.print("[green]✓ 授权成功！[/green]")
            return
        except json.JSONDecodeError:
            console.print("[yellow]警告：YOUTUBE_CLIENT_CONFIG 环境变量格式无效[/yellow]")

    # 引导用户下载凭据
    console.print("""
[yellow]需要 OAuth 凭据文件！[/yellow]

请按以下步骤操作：

1. 前往 Google Cloud Console: https://console.cloud.google.com/
2. 创建项目（或选择已有项目）
3. 启用 YouTube Data API v3:
   API 和服务 → 库 → 搜索 "YouTube Data API v3" → 启用
4. 创建 OAuth 2.0 客户端ID:
   API 和服务 → 凭据 → 创建凭据 → OAuth 客户端 ID
   应用类型选择 "桌面应用"
5. 下载 JSON 文件，重命名为 credentials.json
6. 将文件复制到: {credentials_file}

或者，设置环境变量 YOUTUBE_CLIENT_CONFIG（JSON 格式的完整凭据内容）。
""".format(credentials_file=credentials_file))

    # 询问是否现在粘贴
    if credentials_file.parent.exists():
        console.print(f"\n[dim]凭据文件路径: {credentials_file}[/dim]")


def _oauth_authorize(channel_dir: Path, credentials_file: Path):
    """执行 OAuth 授权流程"""
    from google_auth_oauthlib.flow import InstalledAppFlow

    SCOPES = [
        "https://www.googleapis.com/auth/youtube",
        "https://www.googleapis.com/auth/youtube.readonly",
    ]

    console.print("[cyan]正在启动 OAuth 授权流程...[/cyan]")
    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
    creds = flow.run_local_server(port=0)
    return creds


def sync_youtube_channels() -> tuple[list[dict], list[dict]]:
    """
    同步 YouTube 频道到本地。
    返回: (已配置频道列表, 未配置频道列表)
    """
    # 1. 获取 YouTube API 中的所有频道
    yt_channels = list_youtube_channels()
    console.print(f"[green]✓ YouTube 账号共有 {len(yt_channels)} 个频道[/green]")

    # 2. 分离已配置和未配置的频道
    configured = []
    unconfigured = []

    for ch in yt_channels:
        if is_channel_configured(ch["channel_id"]):
            configured.append(ch)
        else:
            unconfigured.append(ch)

    # 3. 自动创建未配置频道的基础配置
    if unconfigured:
        console.print(f"\n[cyan]发现 {len(unconfigured)} 个未配置的频道，将自动创建配置...[/cyan]")
        for ch in unconfigured:
            # 生成目录名
            safe_name = ch["title"].replace(" ", "-").replace("/", "-")[:30]
            safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in safe_name)
            safe_name = safe_name.lower()

            # 避免目录名冲突
            if (CHANNELS_DIR / safe_name).exists():
                safe_name = f"{safe_name}-{ch['channel_id'][:8]}"

            create_channel_config(ch, safe_name)

    return configured, unconfigured


def display_channels(yt_channels: list[dict], configured: list[dict]) -> None:
    """显示频道列表"""
    table = Table(title="YouTube 频道列表", show_lines=True)
    table.add_column("状态", width=6)
    table.add_column("频道名称", min_width=20)
    table.add_column("Handle", width=15)
    table.add_column("目录", width=20)
    table.add_column("授权", width=6)
    table.add_column("语言", width=8)

    configured_ids = {ch["channel_id"] for ch in configured}

    for ch in yt_channels:
        is_configured = ch["channel_id"] in configured_ids

        # 查找本地目录
        local_dir = ""
        auth_status = "❌"
        for cd in CHANNELS_DIR.iterdir():
            if cd.is_dir():
                config_file = cd / "config.yaml"
                if config_file.exists():
                    try:
                        with open(config_file, encoding="utf-8") as f:
                            cfg = yaml.safe_load(f)
                        if cfg.get("channel", {}).get("channel_id") == ch["channel_id"]:
                            local_dir = cd.name
                            token_file = cd / "token.json"
                            auth_status = "✅" if token_file.exists() else "⚠️"
                            break
                    except Exception:
                        pass

        status_icon = "✅" if is_configured else "🆕"
        table.add_row(
            status_icon,
            ch["title"][:20],
            ch.get("custom_url", "-"),
            local_dir or "-",
            auth_status,
            "zh-TW" if "中文" in ch.get("description", "")[:200] else "en",
        )

    console.print(table)


def main():
    parser = argparse.ArgumentParser(description="YouTube 频道管理器")
    parser.add_argument("--list", action="store_true", help="仅列出所有频道")
    parser.add_argument("--sync", action="store_true", help="从 YouTube 同步频道列表")
    parser.add_argument("--setup", action="store_true", help="引导创建新频道配置")
    parser.add_argument("--auth", metavar="CHANNEL", help="为指定频道进行 OAuth 授权")
    parser.add_argument("--dir", metavar="NAME", help="创建频道配置时指定的目录名")
    args = parser.parse_args()

    # 默认行为：同步并显示
    if not any([args.list, args.sync, args.setup, args.auth]):
        args.sync = True
        args.list = True

    if args.setup:
        console.print("[cyan]创建新频道配置向导...[/cyan]")
        console.print("请先运行 --sync 从 YouTube 同步频道列表。")
        console.print("或手动创建 channels/<频道名>/config.yaml")
        return

    if args.sync:
        configured, unconfigured = sync_youtube_channels()
        console.print(f"[green]✓ 同步完成：{len(configured)} 个已配置，{len(unconfigured)} 个已创建配置[/green]")

    if args.list:
        yt_channels = list_youtube_channels()
        local_channels = get_configured_channels()
        display_channels(yt_channels, local_channels)

    if args.auth:
        setup_channel_credentials(args.auth)


if __name__ == "__main__":
    main()
