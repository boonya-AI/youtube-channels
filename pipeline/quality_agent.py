from __future__ import annotations

"""
Content Quality Agent（v1.0 阶段2）
====================================
视频发布前的综合质量评估：评分 + 硬性阻断规则。

设计原则：
  - 不是只给一个 AI 总分，而是「可硬校验的客观检查」+「AI 语义评估」+「人工审核门」
  - 任一硬性阻断规则命中 => blocked，无论总分多高都不允许自动发布
  - 所有检查项写入 quality_report.json，可追溯、可复核

检查项：
  1. 视频硬检查（ffmpeg）：文件存在、时长、分辨率、音轨、是否静音、文件大小
  2. 事实核验（LLM）：抽取脚本中的事实断言，标注置信度，Flag 高风险断言
  3. 内容评分（LLM）：事实准确度/标题吸引力/结构/合规风险 等维度打分
  4. 人工审核门：quality_report.human_approved 必须为真才放行

用法：
  # CLI
  python pipeline/quality_agent.py --channel science-life --topic-id 001
  # 代码
  from quality_agent import run_quality_check
  report = run_quality_check(channel, topic_id, config)
  if report["verdict"] == "pass":  # 允许进入上传
      ...
"""

import argparse
import json
import re
import subprocess
import sys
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

# 硬性阻断阈值（可按频道 config 覆盖）
DEFAULT_THRESHOLDS = {
    "min_duration_sec": 20,        # 最短时长
    "min_width": 1280,             # 最小分辨率宽
    "min_height": 720,             # 最小分辨率高
    "min_file_size_mb": 0.5,       # 最小文件体积
    "silence_threshold_db": -45,   # 静音判定阈值（dB）
    "min_silence_ratio": 0.9,      # 静音占比超过此值判为静音
    "min_score": 60,               # 综合评分最低线
}

# 评分维度权重
SCORE_WEIGHTS = {
    "fact_accuracy": 0.30,
    "title_appeal": 0.15,
    "structure": 0.15,
    "pacing": 0.10,
    "visual_quality": 0.10,
    "audio_quality": 0.10,
    "compliance": 0.10,
}


# ═══════════════════════ ffmpeg 工具 ═══════════════════════

def _get_ffmpeg_cmd() -> str:
    import shutil
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return "ffmpeg"


def _probe_video(video_path: Path) -> dict:
    """用 ffmpeg 探测视频元数据：时长、分辨率、音轨、音量"""
    info = {"duration_sec": 0.0, "width": 0, "height": 0,
            "has_audio": False, "mean_volume_db": None, "parse_ok": False}
    ff = _get_ffmpeg_cmd()

    # 解析流信息 + Duration
    r = subprocess.run([ff, "-i", str(video_path)], capture_output=True, text=True, timeout=60)
    text = r.stderr or ""

    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", text)
    if m:
        info["duration_sec"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    # 分辨率（取第一个 video stream 的 WxH）
    m = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", text)
    if m:
        info["width"], info["height"] = int(m.group(1)), int(m.group(2))
    # 音轨
    info["has_audio"] = bool(re.search(r"Audio:", text))
    info["parse_ok"] = bool(m or info["duration_sec"])

    # 用 volumedetect 测平均音量（判断静音）
    if info["has_audio"]:
        try:
            vr = subprocess.run(
                [ff, "-i", str(video_path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True, timeout=120,
            )
            vm = re.search(r"mean_volume:\s*(-?\d+\.?\d*)\s*dB", vr.stderr or "")
            if vm:
                info["mean_volume_db"] = float(vm.group(1))
        except Exception:
            pass
    return info


def _check_video(channel: str, topic_id: str, thresholds: dict) -> dict:
    """硬件检查：返回每项结果 + 是否触发阻断"""
    video_path = ROOT / "channels" / channel / "videos" / f"{topic_id}.mp4"
    result = {"path": str(video_path), "exists": video_path.exists(), "checks": []}
    blocked = []

    if not video_path.exists():
        result["checks"].append({"name": "视频文件存在", "pass": False, "detail": "文件不存在"})
        blocked.append("视频文件不存在")
        result["blocked"] = blocked
        return result

    result["checks"].append({"name": "视频文件存在", "pass": True, "detail": ""})

    size_mb = video_path.stat().st_size / 1024 / 1024
    result["size_mb"] = round(size_mb, 2)
    ok_size = size_mb >= thresholds["min_file_size_mb"]
    result["checks"].append({
        "name": "文件体积", "pass": ok_size,
        "detail": f"{size_mb:.2f} MB (最低 {thresholds['min_file_size_mb']} MB)",
    })
    if not ok_size:
        blocked.append("文件体积过小")

    try:
        info = _probe_video(video_path)
        result["probe"] = info

        ok_dur = info["duration_sec"] >= thresholds["min_duration_sec"]
        result["checks"].append({
            "name": "视频时长", "pass": ok_dur,
            "detail": f"{info['duration_sec']:.1f}s (最低 {thresholds['min_duration_sec']}s)",
        })
        if not ok_dur:
            blocked.append("视频时长不足")

        ok_res = info["width"] >= thresholds["min_width"] and info["height"] >= thresholds["min_height"]
        result["checks"].append({
            "name": "分辨率", "pass": ok_res,
            "detail": f"{info['width']}x{info['height']} (最低 {thresholds['min_width']}x{thresholds['min_height']})",
        })
        if not ok_res:
            blocked.append("分辨率不达标")

        result["checks"].append({
            "name": "音轨存在", "pass": info["has_audio"],
            "detail": "有音轨" if info["has_audio"] else "无音轨",
        })
        if not info["has_audio"]:
            blocked.append("无音轨")

        # 静音判定：mean_volume 低于阈值
        if info["mean_volume_db"] is not None:
            ok_vol = info["mean_volume_db"] > thresholds["silence_threshold_db"]
            result["checks"].append({
                "name": "非静音", "pass": ok_vol,
                "detail": f"平均音量 {info['mean_volume_db']:.1f} dB",
            })
            if not ok_vol:
                blocked.append("音轨为静音")
        else:
            result["checks"].append({
                "name": "非静音", "pass": True,
                "detail": "音量检测不可用，跳过（不阻断）",
            })
    except Exception as e:
        blocked.append(f"视频探测失败: {e}")
        result["checks"].append({"name": "视频探测", "pass": False, "detail": str(e)})

    result["blocked"] = blocked
    return result


# ═══════════════════════ 脚本事实核验 + 评分（LLM）═══════════════════════

def _find_script(channel: str, topic_id: str) -> Path | None:
    scripts_dir = ROOT / "channels" / channel / "scripts"
    if not scripts_dir.exists():
        return None
    files = list(scripts_dir.glob(f"{topic_id}_*.md"))
    return files[0] if files else None


def _ai_evaluate(script_text: str, config: dict) -> dict:
    """用 LLM 做事实核验 + 内容评分，返回结构化结果"""
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        from llm_provider import get_llm_provider
        provider = get_llm_provider(config)

        system = (
            "你是科普视频内容审核专家。请对用户提供的繁体中文科普脚本做事实核验与质量评分。"
            "只输出 JSON，不要任何解释文字。"
        )
        prompt = f"""请分析以下科普视频脚本，输出一个 JSON 对象，格式严格如下：

{{
  "facts": [
    {{"claim": "脚本中的事实断言", "confidence": "high|medium|low", "note": "简述依据或疑点"}}
  ],
  "scores": {{
    "fact_accuracy": 0-100整数,
    "title_appeal": 0-100整数,
    "structure": 0-100整数,
    "pacing": 0-100整数,
    "visual_quality": 0-100整数,
    "audio_quality": 0-100整数,
    "compliance": 0-100整数
  }},
  "compliance_issues": ["违规或误导性表述列表，没有则空数组"],
  "summary": "一句话总体评价"
}}

注意：
- facts 只提取可被证伪的客观事实断言，主观 opinion 不要列入。
- 对看起来可疑、过时、夸张或缺乏共识的断言，confidence 标 low。
- compliance 检查：政治/宗教/医疗误导/夸大功效/争议性社会议题等。
- 视觉与音频质量若脚本中无法判断，给 70 的中性分。

脚本内容：
{script_text[:8000]}
"""
        result = provider.chat_json(prompt, system, config, max_tokens=4000)
        return {"ok": True, "data": result}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ═══════════════════════ 主流程 ═══════════════════════

def run_quality_check(channel: str, topic_id: str, config: dict = None,
                      auto_approve: bool = False) -> dict:
    """
    执行完整质量检查，返回 report dict。
    auto_approve: CI 模式自动标记人工审核通过（谨慎使用；v1.0 人工审核门默认关闭）
    """
    if config is None:
        cfg_path = ROOT / "channels" / channel / "config.yaml"
        config = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}

    thresholds = dict(DEFAULT_THRESHOLDS)
    # 允许 config 覆盖（video.quality 节点）
    thresholds.update(config.get("video", {}).get("quality", {}) or {})

    report = {
        "channel": channel,
        "topic_id": topic_id,
        "checked_at": datetime.now().isoformat(),
        "video_check": {},
        "fact_check": {},
        "scores": {},
        "scores_source": "",
        "shadow_score": None,
        "compliance_issues": [],
        "blocked_reasons": [],
        "human_approved": auto_approve,
        "verdict": "blocked",
    }

    # 1. 视频硬检查
    console.print("[cyan]🔍 视频硬检查...[/cyan]")
    vc = _check_video(channel, topic_id, thresholds)
    report["video_check"] = vc
    report["blocked_reasons"].extend(vc.get("blocked", []))

    # 2. 脚本 AI 核验 + 评分
    script = _find_script(channel, topic_id)
    shadow = None
    if script:
        try:
            from shadow_score import score_text
            shadow = score_text(script.read_text(encoding="utf-8"), config)
            report["shadow_score"] = shadow
        except Exception as e:
            report["shadow_score"] = {"error": str(e)}
        console.print(f"[cyan]🧠 AI 事实核验与评分: {script.name}[/cyan]")
        ai = _ai_evaluate(script.read_text(encoding="utf-8"), config)
        if ai.get("ok"):
            data = ai["data"]
            report["fact_check"] = {
                "facts": data.get("facts", []),
                "summary": data.get("summary", ""),
                "high_risk_count": sum(1 for f in data.get("facts", []) if f.get("confidence") == "low"),
                "verified": True,
            }
            report["scores"] = data.get("scores", {})
            report["scores_source"] = "ai"
            report["compliance_issues"] = data.get("compliance_issues", [])
        else:
            # 降级策略：AI 核验不可用（如 provider 未配置）属于运维问题，不是内容问题。
            # 标记为"未核验"，用中性分，不硬阻断——避免配置缺失卡死整条流水线。
            # 但人工审核门仍在，未核验内容需要人工确认后才能发布。
            report["fact_check"] = {
                "facts": [], "summary": "", "high_risk_count": 0,
                "verified": False, "warning": f"AI 核验不可用: {ai.get('error', '')}",
            }
            use_shadow = bool(
                (config.get("video", {}).get("quality", {}) or {}).get("use_shadow_fallback", False)
            )
            if use_shadow and shadow and shadow.get("scores"):
                report["scores"] = dict(shadow["scores"])
                report["scores_source"] = "shadow"
            else:
                report["scores"] = {k: 70 for k in SCORE_WEIGHTS}  # 中性分
                report["scores_source"] = "neutral"
            report["compliance_issues"] = []
    else:
        report["blocked_reasons"].append("未找到脚本文件")

    # 3. 计算加权总分
    scores = report["scores"]
    if scores:
        try:
            total = sum(scores.get(k, 0) * w for k, w in SCORE_WEIGHTS.items())
            report["weighted_score"] = round(total, 1)
        except Exception:
            report["weighted_score"] = 0
    else:
        report["weighted_score"] = 0

    # 4. 硬性阻断规则汇总
    hard_rules = []
    # 规则：事实核验低置信度断言（高风险未解决）
    high_risk = report["fact_check"].get("high_risk_count", 0)
    if high_risk > 0:
        hard_rules.append(f"存在 {high_risk} 条低置信度事实断言（需核实）")
    # 规则：合规问题
    if report["compliance_issues"]:
        hard_rules.append(f"合规问题: {'; '.join(report['compliance_issues'][:3])}")
    # 规则：评分不足
    if report["weighted_score"] < thresholds["min_score"]:
        hard_rules.append(f"综合评分 {report['weighted_score']} 低于 {thresholds['min_score']}")
    # 规则：人工审核门
    if not report["human_approved"]:
        hard_rules.append("未经人工审核（human_approved=false）")

    all_blocked = report["blocked_reasons"] + hard_rules
    report["blocked_reasons"] = all_blocked
    report["verdict"] = "blocked" if all_blocked else "pass"

    # 5. 写报告
    report_dir = ROOT / "channels" / channel / "quality"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{topic_id}_quality_report.json"
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


def approve(channel: str, topic_id: str, approved: bool = True, note: str = "") -> dict:
    """人工审核：更新 quality_report 的 human_approved 字段并重算 verdict"""
    report_path = ROOT / "channels" / channel / "quality" / f"{topic_id}_quality_report.json"
    if not report_path.exists():
        return {"ok": False, "error": "质量报告不存在，请先运行检查"}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["human_approved"] = approved
    report["human_note"] = note
    report["reviewed_at"] = datetime.now().isoformat()

    # 移除人工审核相关的阻断原因，重新判定
    reasons = [r for r in report.get("blocked_reasons", []) if "未经人工审核" not in r]
    if not approved:
        reasons.append("人工审核未通过")
    report["blocked_reasons"] = reasons
    report["verdict"] = "blocked" if reasons else "pass"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "verdict": report["verdict"], "report": report}


def main():
    parser = argparse.ArgumentParser(description="Content Quality Agent - 发布前质量门禁")
    parser.add_argument("--channel", "-c", required=True, help="频道目录名")
    parser.add_argument("--topic-id", "-t", required=True, help="选题 ID")
    parser.add_argument("--approve", action="store_true", help="人工审核通过（更新报告）")
    parser.add_argument("--reject", action="store_true", help="人工审核驳回")
    parser.add_argument("--note", default="", help="审核备注")
    parser.add_argument("--auto-approve", action="store_true", help="CI 模式自动通过人工审核门")
    args = parser.parse_args()

    if args.approve or args.reject:
        result = approve(args.channel, args.topic_id, approved=args.approve, note=args.note)
        console.print(f"[green]审核结果: {result.get('verdict', 'error')}[/green]")
        return

    cfg_path = ROOT / "channels" / args.channel / "config.yaml"
    config = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    report = run_quality_check(args.channel, args.topic_id, config, auto_approve=args.auto_approve)

    console.print("\n" + "=" * 56)
    verdict_color = "green" if report["verdict"] == "pass" else "red"
    console.print(f"质量检查结论: [{verdict_color}]{report['verdict']}[/{verdict_color}]")
    console.print(f"综合评分: {report['weighted_score']}")
    console.print(f"报告: {report['report_path']}")
    if report["blocked_reasons"]:
        console.print("[red]阻断原因:[/red]")
        for r in report["blocked_reasons"]:
            console.print(f"  - {r}")
    sys.exit(0 if report["verdict"] == "pass" else 1)


if __name__ == "__main__":
    main()
