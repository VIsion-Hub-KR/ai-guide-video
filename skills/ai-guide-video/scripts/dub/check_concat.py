"""check_concat.py <merged.mp4>: 합본 검증 — 전체 디코딩 오류, 음량(LUFS), 자막 순서·겹침, 이음새 화면 일치(덩어리 시작 0.5초·끝 1초 전)."""
import json, os, re, subprocess, sys
import numpy as np
def preview_audio():
    """Check the actual opening mix against aligned foreground and music stems."""
    import argparse
    ap = argparse.ArgumentParser(description="미리보기 배경음 검증")
    ap.add_argument("movie")
    ap.add_argument("frames",type=int)
    ap.add_argument("foreground",help="48 kHz stereo float32le, no music")
    ap.add_argument("music",help="48 kHz stereo float32le, after ducking")
    ap.add_argument("--fps",type=float,default=30)
    args = ap.parse_args(sys.argv[2:])
    if args.frames<=0 or args.fps<=0:
        ap.error("프레임 수와 초당 프레임 수를 확인하세요.")
    length = round(48000*args.frames/args.fps)
    def stem(path):
        a = np.fromfile(path,dtype="<f4")
        if a.size!=2*length or not np.isfinite(a).all():
            ap.error(f"미리보기 음원 규격 또는 길이 오류 {path}")
        return a.reshape(-1,2)
    fg = stem(args.foreground)
    music = stem(args.music)
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",args.movie,"-map","0:a:0",
           "-t",f"{length/48000:.9f}","-ac","2","-ar","48000","-f","f32le","-"])
    if len(raw)!=length*8:
        ap.error("완성본 미리보기 음원 길이가 맞지 않습니다.")
    actual = np.frombuffer(raw,dtype="<f4").reshape(-1,2)
    def rms(x):
        return float(np.sqrt(np.mean(x*x,dtype=np.float64)))
    if min(rms(fg),rms(music))<1e-6 or not np.isfinite(actual).all():
        ap.error("비어 있거나 잘못된 음원입니다.")
    remaining = actual-fg
    level = float(20*np.log10(max(rms(remaining),1e-10)/rms(fg)))
    matches=[]
    for a,b in zip(np.array_split(remaining,3),np.array_split(music,3)):
        if rms(b)<1e-5 or rms(a)<1e-5:
            matches.append(0.0)
        else:
            matches.append(float(np.mean(a*b,dtype=np.float64)/(rms(a)*rms(b))))
    valid = min(matches)>.95 and -20<=level<=-12
    print(json.dumps(dict(frames=args.frames,music_db=round(level,2),
                          match=[round(c,5) for c in matches],passed=valid)))
    return 0 if valid else 1

if sys.argv[1:2] == ["--preview"]:
    sys.exit(preview_audio())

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
