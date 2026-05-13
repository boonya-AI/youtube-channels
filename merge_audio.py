"""快速合并分镜音频为完整音频 + 生成 timeline JSON"""
import sys, io
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from pathlib import Path
import json, subprocess

ROOT = Path(__file__).parent
shots_dir = ROOT / "channels" / "science-life" / "audio" / "001_shots"
output = ROOT / "channels" / "science-life" / "audio" / "001.mp3"
timeline_path = ROOT / "channels" / "science-life" / "audio" / "001_timeline.json"

# 找到 imageio-ffmpeg 自带的 ffmpeg/ffprobe
import imageio_ffmpeg
FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()
FFPROBE_BIN = FFMPEG_BIN.replace("ffmpeg", "ffprobe")
if not Path(FFPROBE_BIN).exists():
    # 尝试其他命名格式
    probe_dir = Path(FFMPEG_BIN).parent
    for p in probe_dir.glob("*ffprobe*"):
        FFPROBE_BIN = str(p)
        break

def get_duration(mp3_path):
    """用 ffprobe 获取音频时长（秒），如果没有则用 ffmpeg"""
    # 先尝试用 imageio-ffmpeg 的 ffmpeg
    cmd = [FFMPEG_BIN, "-i", str(mp3_path),
           "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    # 从 stderr 中解析 Duration
    import re
    match = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", result.stderr)
    if match:
        h, m, s = float(match.group(1)), float(match.group(2)), float(match.group(3))
        return h * 3600 + m * 60 + s
    return 0.0

def merge_with_ffmpeg():
    files = sorted(shots_dir.glob("*.mp3"))
    if not files:
        print(f"[!] 没有找到 mp3 文件: {shots_dir}")
        return

    print(f"[*] 找到 {len(files)} 个音频文件")
    print(f"[*] ffmpeg: {FFMPEG_BIN}")

    # 生成 concat 列表文件
    list_file = ROOT / "concat_list.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for fp in files:
            abs_path = str(fp.resolve()).replace("\\", "/")
            f.write(f"file '{abs_path}'\n")

    # 用 ffmpeg concat 合并（stream copy，无重编码）
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file.resolve()),
        "-c", "copy",
        str(output.resolve())
    ]

    print("[*] 执行合并...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[!] ffmpeg 错误: {result.stderr}")
        return
    print(f"[OK] 合并完成: {output.name}")

    list_file.unlink()  # 清理临时文件

    # 生成 timeline
    timeline = []
    t = 0.0
    for i, fp in enumerate(files):
        dur = get_duration(fp)
        timeline.append({
            "shot_idx": i,
            "file": fp.name,
            "start": round(t, 2),
            "duration": round(dur, 2),
            "end": round(t + dur, 2)
        })
        t += dur

    with open(timeline_path, "w", encoding="utf-8") as f:
        json.dump(timeline, f, ensure_ascii=False, indent=2)
    print(f"[OK] Timeline 已保存 ({t:.1f}s 总时长)")

if __name__ == "__main__":
    merge_with_ffmpeg()
