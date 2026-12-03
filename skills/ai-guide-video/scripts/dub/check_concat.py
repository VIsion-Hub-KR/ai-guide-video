"""check_concat.py <merged.mp4>: 합본 검증 — 전체 디코딩 오류, 음량(LUFS), 자막 순서·겹침, 이음새 화면 일치(덩어리 시작 0.5초·끝 1초 전)."""
import json, os, re, subprocess, sys
import numpy as np
mp4 = sys.argv[1]; meta = json.load(open(os.path.splitext(mp4)[0] + "_concat.json"))
def run(c): return subprocess.run(c, capture_output=True, text=True)
dec = run(["ffmpeg", "-v", "error", "-i", mp4, "-f", "null", "-"]); print("decode errors:", len(dec.stderr.strip().splitlines()))
ln = run(["ffmpeg", "-v", "info", "-i", mp4, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-vn", "-f", "null", "-"]).stderr
m = json.loads(ln[ln.rfind("{"):ln.rfind("}") + 1]); print("loudness:", m["input_i"], "LUFS, TP", m["input_tp"])
srt = open(os.path.splitext(mp4)[0] + ".srt", encoding="utf-8").read().strip()
def ps(t): h, mi, s = t.split(":"); s, ms = s.split(","); return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000
cues = [[ps(x.strip()) for x in b.splitlines()[1].split("-->")] for b in re.split(r"\n\s*\n", srt)]
ov = sum(1 for a, b in zip(cues, cues[1:]) if b[0] < a[1] - 1e-3); back = sum(1 for a, b in zip(cues, cues[1:]) if b[0] < a[0])
print("cues", len(cues), "overlaps", ov, "out-of-order", back, "last end", round(cues[-1][1], 2))
def frame(p, t):
    b = run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", p, "-frames:v", "1", "-vf", "scale=480:270,format=gray", "-f", "rawvideo", "-"]).stdout
    return np.frombuffer(b.encode("latin1") if isinstance(b, str) else b, np.uint8)
def frameb(p, t):
    b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", p, "-frames:v", "1", "-vf", "scale=480:270,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(b, np.uint8).astype(np.int16)
for ch, off in zip(meta["chunks"], meta["offsets"]):
    for dt in (0.5, ch["video_duration"] - 1.0):
        a, b = frameb(mp4, off + dt), frameb(ch["file"], dt)
        d = float((np.abs(a - b) > 30).mean()) if a.size == b.size and a.size else 1.0
        print(f"  seam {os.path.basename(ch['file'])} @{dt:.1f}: diff {d * 100:.2f}%")
print("duration expected", round(meta["expected_duration"], 3))
