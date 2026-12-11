from __future__ import annotations

"""
Analytics Strategy Agent（v1.0 阶段5 / MVP）
=============================================
数据反向驱动选题 —— 让数据反哺下一轮内容生产，形成闭环：

  内容生产 → 内容发布 → 数据回收 → 策略优化 → 下一轮内容生产

MVP 只回答四个问题（深度分析放 v2.0）：
  1. 哪种选题表现最好？（按 category 聚合 views/virality）
  2. 哪种标题点击率高？（当前无 CTR 数据，用 virality 近似 + 标注待接入）
  3. 哪个时间段发布效果好？（按 published_at 小时聚合 views）
  4. 下一批应该做什么？（输出建议 + 可选写回 config.topic_preferences）

输出：
  channels/{ch}/analytics/strategy_report_{week}.md
  channels/{ch}/analytics/strategy.json  （机器可读，供 generate_topics 消费）

用法：
  python pipeline/strategy_agent.py --channel science-life
  python pipeline/strategy_agent.py --channel science-life --apply   # 写回策略到 config
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

if sys.platform == "win32":
    import io
    if sys.stdout.encoding != 'utf-8':
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = Path(__file__).parent.parent


def load_config(channel: str) -> tuple[dict, Path]:
    cfg = ROOT / "channels" / channel / "config.yaml"
    if not cfg.exists():
        cfg = ROOT / "template" / "config.yaml"
    return yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}, cfg


def load_all_topics(channel: str) -> list[dict]:
    sys.path.insert(0, str(Path(__file__).parent))
    from db import get_db
    return get_db().list_topics(channel)


def analyze(channel: str) -> dict:
    """核心分析：回答四个问题"""
    topics = load_all_topics(channel)
    config, _ = load_config(channel)

    # 只看有数据的（已发布或有浏览量）
    published = [t for t in topics if t.get("status") in ("published", "scheduled") or (t.get("views") or 0) > 0]
    pool = published if published else topics  # 冷启动：没有发布数据时用全量选题的 virality 近似

    # Q1: 哪种选题表现最好（按 category）
    cat_stats = defaultdict(lambda: {"count": 0, "views": 0, "virality": 0})
    for t in pool:
        cat = t.get("category") or "未分类"
        cat_stats[cat]["count"] += 1
        cat_stats[cat]["views"] += t.get("views") or 0
        cat_stats[cat]["virality"] += t.get("estimated_virality") or 0
    cat_ranking = sorted(
        [{"category": k, **v, "avg_views": round(v["views"] / v["count"], 1),
          "avg_virality": round(v["virality"] / v["count"], 1)}
         for k, v in cat_stats.items()],
        key=lambda x: (x["avg_views"], x["avg_virality"]), reverse=True,
    )

    # Q2: 标题点击率（当前无 CTR 字段，用 virality 近似，明确标注）
    title_ranking = sorted(
        [{"id": t.get("id"), "topic": t.get("topic"), "hook": t.get("hook", ""),
          "virality": t.get("estimated_virality") or 0, "views": t.get("views") or 0}
         for t in pool],
        key=lambda x: (x["views"], x["virality"]), reverse=True,
    )[:5]

    # Q3: 哪个时间段发布效果好（按 published_at 小时聚合）
    hour_stats = defaultdict(lambda: {"count": 0, "views": 0})
    for t in published:
        pa = t.get("published_at") or ""
        if "T" in pa:
            try:
                hour = int(pa.split("T")[1][:2])
                hour_stats[hour]["count"] += 1
                hour_stats[hour]["views"] += t.get("views") or 0
            except Exception:
                pass
    if hour_stats:
        hour_ranking = sorted(
            [{"hour": h, "count": v["count"], "avg_views": round(v["views"] / v["count"], 1)}
             for h, v in hour_stats.items()],
            key=lambda x: x["avg_views"], reverse=True,
        )
    else:
        hour_ranking = []  # 无发布数据

    # Q4: 下一批选题建议
    top_cats = [c["category"] for c in cat_ranking[:2] if c["category"] != "未分类"]
    top_keywords = []
    for c in cat_ranking[:2]:
        for t in pool:
            if (t.get("category") or "未分类") == c["category"]:
                kws = t.get("keywords") or []
                if isinstance(kws, str):
                    try:
                        kws = json.loads(kws)
                    except Exception:
                        kws = []
                top_keywords.extend(kws[:2])

    existing_prefs = config.get("ai", {}).get("topic_preferences", [])
    suggested_prefs = []
    for cat in top_cats:
        suggested_prefs.append(f"{cat}相关的日常现象与冷知识")
    # 保留原有偏好中未被覆盖的
    for p in existing_prefs:
        if p not in suggested_prefs and len(suggested_prefs) < 5:
            suggested_prefs.append(p)

    return {
        "channel": channel,
        "generated_at": datetime.now().isoformat(),
        "data_mode": "real" if published else "cold_start_proxy",
        "sample_size": len(pool),
        "q1_best_categories": cat_ranking,
        "q2_best_titles": title_ranking,
        "q2_note": "当前无 CTR 数据，用 estimated_virality/views 近似；接入 YouTube Analytics CTR 后升级",
        "q3_best_hours": hour_ranking,
        "q3_note": "无发布记录时不输出时段建议" if not hour_ranking else "",
        "q4_suggested_preferences": suggested_prefs[:5],
        "q4_top_keywords": list(dict.fromkeys(top_keywords))[:10],
    }


def render_report(data: dict) -> str:
    """渲染人类可读的 Markdown 策略报告"""
    lines = [
        f"# 📊 运营策略报告 — {data['channel']}",
        "",
        f"> 生成时间：{data['generated_at']}",
        f"> 数据模式：{'真实发布数据' if data['data_mode']=='real' else '冷启动近似（用选题潜力分）'}（样本 {data['sample_size']}）",
        "",
        "---",
        "",
        "## 1️⃣ 哪种选题表现最好？",
        "",
    ]
    if data["q1_best_categories"]:
        lines.append("| 分类 | 数量 | 平均播放 | 平均潜力 |")
        lines.append("|---|---|---|---|")
        for c in data["q1_best_categories"]:
            lines.append(f"| {c['category']} | {c['count']} | {c['avg_views']} | {c['avg_virality']} |")
    else:
        lines.append("_暂无数据_")

    lines += ["", "## 2️⃣ 哪种标题点击率高？", "", f"> {data['q2_note']}", ""]
    for i, t in enumerate(data["q2_best_titles"], 1):
        lines.append(f"{i}. **{t['topic']}** — 潜力 {t['virality']}, 播放 {t['views']}")
        if t.get("hook"):
            lines.append(f"   - 钩子：{t['hook']}")

    lines += ["", "## 3️⃣ 哪个时间段发布效果好？", ""]
    if data["q3_best_hours"]:
        lines.append("| 时段 | 样本 | 平均播放 |")
        lines.append("|---|---|---|")
        for h in data["q3_best_hours"]:
            lines.append(f"| {h['hour']}:00 | {h['count']} | {h['avg_views']} |")
    else:
        lines.append(f"_{data['q3_note']}_")

    lines += ["", "## 4️⃣ 下一批应该做什么？", ""]
    lines.append("**建议选题偏好**（可直接写回 config）：")
    for p in data["q4_suggested_preferences"]:
        lines.append(f"- {p}")
    lines.append("")
    lines.append("**高频关键词**：" + "、".join(data["q4_top_keywords"]) if data["q4_top_keywords"] else "_暂无_")

    lines += [
        "",
        "---",
        "",
        "## 🔄 闭环状态",
        "",
        "```",
        "内容生产 → 内容发布 → 数据回收 → 策略优化 → 下一轮内容生产",
        "```",
        "",
        "> 运行 `python pipeline/strategy_agent.py --channel {ch} --apply` 将建议写回选题偏好。",
    ]
    return "\n".join(lines)


def apply_strategy(channel: str, data: dict) -> bool:
    """将策略建议写回 config 的 ai.topic_preferences，供 generate_topics 消费"""
    config, cfg_path = load_config(channel)
    prefs = data.get("q4_suggested_preferences", [])
    if not prefs:
        return False
    config.setdefault("ai", {})["topic_preferences"] = prefs
    # 写回时保留注释较困难，直接 dump（config 为简单结构）
    cfg_path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return True


def main():
    parser = argparse.ArgumentParser(description="Analytics Strategy Agent - 数据驱动策略")
    parser.add_argument("--channel", "-c", required=True)
    parser.add_argument("--apply", action="store_true", help="将选题建议写回 config.topic_preferences")
    args = parser.parse_args()

    data = analyze(args.channel)
    report = render_report(data)

    out_dir = ROOT / "channels" / args.channel / "analytics"
    out_dir.mkdir(parents=True, exist_ok=True)
    week = datetime.now().strftime("%Y%m%d")
    md_path = out_dir / f"strategy_report_{week}.md"
    json_path = out_dir / "strategy.json"
    md_path.write_text(report, encoding="utf-8")
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    console.print(f"[green]✓ 策略报告: {md_path}[/green]")
    console.print(f"[green]✓ 机器可读: {json_path}[/green]")
    if args.apply:
        if apply_strategy(args.channel, data):
            console.print("[green]✓ 已写回选题偏好到 config.yaml[/green]")
        else:
            console.print("[yellow]无可写回的建议[/yellow]")


if __name__ == "__main__":
    main()
