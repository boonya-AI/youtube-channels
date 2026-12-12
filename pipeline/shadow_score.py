from __future__ import annotations

"""
影子评分（能力建设期质量基线）
==============================

在还没有真实播放/CTR 数据时，用可解释的启发式规则给脚本、标题、钩子打分，
作为 quality_agent 的辅助字段，不替代人工审核，也不绕过任何硬阻断规则。

用法：
  python pipeline/shadow_score.py --evaluate
  python pipeline/shadow_score.py --script channels/science-life/scripts/004_xxx.md
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Optional

import yaml

ROOT = Path(__file__).parent.parent
if sys.platform == "win32":
    import io
    if sys.stdout.encoding != "utf-8":
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        except Exception:
            pass

DIMENSIONS = (
    "fact_accuracy",
    "title_appeal",
    "structure",
    "pacing",
    "visual_quality",
    "audio_quality",
    "compliance",
)
WEIGHTS = {
    "fact_accuracy": 0.30,
    "title_appeal": 0.15,
    "structure": 0.15,
    "pacing": 0.10,
    "visual_quality": 0.10,
    "audio_quality": 0.10,
    "compliance": 0.10,
}
SURPRISE_WORDS = ("竟然", "原來", "驚人", "沒想到", "卻", "真相", "秘密", "反而")
ABSOLUTE_CLAIMS = ("一定", "絕對", "保證", "根治", "百分之百", "100%")
COMPLIANCE_HINTS = ("排毒", "抗癌", "治好", "政治", "操控")


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> int:
    return int(max(low, min(high, value)))


def load_config(channel: Optional[str] = None) -> dict:
    if not channel:
        return {}
    path = ROOT / "channels" / channel / "config.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}


def _blacklist(config: dict) -> list[str]:
    ai = config.get("ai", {}) or {}
    quality = (config.get("video", {}) or {}).get("quality", {}) or {}
    return list(ai.get("topic_blacklist", []) or []) + list(quality.get("compliance_blacklist", []) or [])


def score_text(text: str, config: Optional[dict] = None) -> dict:
    """对一段脚本/标题/钩子做确定性影子评分。"""
    config = config or {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = next((line for line in lines if line.startswith("#")), lines[0] if lines else "")
    title = title.lstrip("#").strip()
    hook = lines[1][:160] if len(lines) > 1 else title[:160]

    hit_words = [w for w in _blacklist(config) if w and w in text]
    hint_hits = [w for w in COMPLIANCE_HINTS if w and w in text]
    for word in hint_hits:
        if word not in hit_words:
            hit_words.append(word)
    numbers = len(re.findall(r"\d+", text))
    segments = len(re.findall(r"\[?(?:SEGMENT|HOOK|CTA)", text, re.I)) + text.count("旁白：")
    visual_prompts = text.count("畫面：") + text.count("visual_prompt") + text.count("画面：")
    absolute_hits = [w for w in ABSOLUTE_CLAIMS if w in text]
    has_question = "?" in title or "？" in title
    has_surprise = any(w in title or w in hook for w in SURPRISE_WORDS)
    has_evidence = any(w in text for w in ("研究", "科學家", "數據", "實驗", "證據"))

    title_score = 78
    if has_question:
        title_score += 10
    if has_surprise:
        title_score += 6
    if re.search(r"\d", title):
        title_score += 5
    if "為什麼" in title or "为什么" in title:
        title_score += 6
    if 10 <= len(title) <= 40:
        title_score += 5
    else:
        title_score -= 5

    fact_score = 84 + min(numbers, 6) * 2
    if has_evidence:
        fact_score += 5
    if absolute_hits:
        fact_score -= 18

    structure_score = 74 + min(segments, 6) * 4
    if "[HOOK]" in text.upper() or "HOOK" in text.upper():
        structure_score += 6
    if "CTA" in text.upper():
        structure_score += 6

    pacing_score = 78
    content_cfg = config.get("content", {}) or {}
    wpm = int(content_cfg.get("word_count_per_minute", 180))
    minutes = float(content_cfg.get("target_duration_min", 5))
    target_chars = max(wpm * minutes, 1)
    if len(text) >= target_chars * 0.3:
        ratio = len(text) / target_chars
        pacing_score = clamp(90 - abs(math.log(max(ratio, 0.01))) * 28)

    visual_score = 76 + min(visual_prompts, 6) * 4
    audio_score = 76
    if config.get("tts", {}).get("provider"):
        audio_score += 4

    compliance_score = 95 - len(hit_words) * 32
    if absolute_hits:
        compliance_score -= 22

    scores = {
        "fact_accuracy": clamp(fact_score),
        "title_appeal": clamp(title_score),
        "structure": clamp(structure_score),
        "pacing": clamp(pacing_score),
        "visual_quality": clamp(visual_score),
        "audio_quality": clamp(audio_score),
        "compliance": clamp(compliance_score),
    }
    weighted = round(sum(scores[k] * WEIGHTS[k] for k in DIMENSIONS), 1)
    if scores["compliance"] < 60:
        weighted = min(weighted, 74.0)
    return {
        "scores": scores,
        "weighted_score": weighted,
        "source": "shadow-heuristic",
        "title": title[:120],
        "notes": {
            "blacklist_hits": hit_words,
            "absolute_claims": absolute_hits,
            "numbers": numbers,
            "segments": segments,
            "visual_prompts": visual_prompts,
            "chars": len(text),
        },
    }


def score_entry(entry: dict, config: Optional[dict] = None) -> dict:
    text = "\n".join(
        str(entry.get(k, "") or "") for k in ("title", "hook", "script_excerpt")
    )
    shadow = score_text(text, config)
    human = entry.get("human_scores") or {}
    deltas = {k: round(shadow["scores"][k] - human[k], 1) for k in DIMENSIONS if k in human}
    result = {
        "id": entry.get("id", ""),
        "topic": entry.get("topic", ""),
        "shadow": shadow,
        "human_scores": human,
        "deltas": deltas,
        "mae": round(sum(abs(v) for v in deltas.values()) / max(len(deltas), 1), 1),
        "human_verdict": entry.get("human_verdict", ""),
        "shadow_pass": shadow["weighted_score"] >= 80,
        "needs_human_review": bool(entry.get("needs_human_review")),
    }
    return result


def evaluate_golden_set(path: Optional[Path] = None, config: Optional[dict] = None,
                        output: Optional[Path] = None) -> dict:
    path = path or ROOT / "manual" / "quality_golden_set.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    results = [score_entry(e, config) for e in payload.get("entries", [])]
    if not results:
        raise ValueError("golden set 为空")

    all_deltas = [abs(v) for r in results for v in r["deltas"].values()]
    mae = round(sum(all_deltas) / max(len(all_deltas), 1), 1)
    within_10 = round(sum(1 for v in all_deltas if v <= 10) / max(len(all_deltas), 1), 3)
    verdict_match = round(
        sum(1 for r in results if r["shadow_pass"] == (r["human_verdict"] == "pass"))
        / len(results), 3
    )
    false_release = [
        r["id"] for r in results if r["human_verdict"] == "block" and r["shadow_pass"]
    ]
    report = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "golden_set_version": payload.get("version", ""),
        "seed_labels": all(r["needs_human_review"] for r in results),
        "entries": len(results),
        "mae": mae,
        "within_10_rate": within_10,
        "verdict_match_rate": verdict_match,
        "false_release_ids": false_release,
        "exit_targets": {"mae": 10, "within_10_rate": 0.8, "verdict_match_rate": 0.9, "false_release": 0},
        "results": results,
    }
    output = output or ROOT / "reports" / "shadow_score_report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="影子评分（能力建设期质量基线）")
    parser.add_argument("--evaluate", action="store_true", help="评估 golden set 并输出报告")
    parser.add_argument("--script", help="只给单个脚本文件评分")
    parser.add_argument("--channel", default="science-life", help="读取频道 config 以加载黑名单与目标时长")
    parser.add_argument("--golden", help="自定义 golden set 路径")
    parser.add_argument("--output", help="自定义报告输出路径")
    args = parser.parse_args()

    config = load_config(args.channel)
    if args.script:
        text = Path(args.script).read_text(encoding="utf-8")
        result = score_text(text, config)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    report = evaluate_golden_set(
        Path(args.golden) if args.golden else None,
        config,
        Path(args.output) if args.output else None,
    )
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    if report["false_release_ids"]:
        print("误放行条目:", ", ".join(report["false_release_ids"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
