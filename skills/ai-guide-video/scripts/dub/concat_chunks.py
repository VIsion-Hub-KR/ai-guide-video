"""concat_chunks.py <out.mp4> <chunk1.mp4> <chunk2.mp4> ...
덩어리 더빙본을 1편으로 잇는다(Windows 05편 concat_05.py 방식). 영상은 다시 인코딩하지 않고 잇고, 음성은 각 덩어리
영상 길이에 맞춰 자른 뒤 한 번 인코딩한다(이음새 틈 없음). 자막은 각 덩어리 .srt(영상과 같은 이름)를 영상 길이만큼 옮겨 합친다."""
import json, os, re, subprocess, sys, tempfile
out_mp4, files = sys.argv[1], sys.argv[2:]
out_srt = os.path.splitext(out_mp4)[0] + ".srt"
work = tempfile.mkdtemp(prefix="concat_")
def run(c): subprocess.run(c, check=True)
def vdur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                                 "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip())
durs = [vdur(f) for f in files]
lst = os.path.join(work, "v.txt")
with open(lst, "w") as f:
    for i, p in enumerate(files):
        vo = os.path.join(work, f"v{i}.mp4"); run(["ffmpeg", "-v", "error", "-y", "-i", p, "-map", "0:v", "-c", "copy", vo])
        f.write(f"file '{vo}'\n")
vid = os.path.join(work, "video.mp4"); run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid])
args = ["ffmpeg", "-v", "error", "-y"]
for p in files: args += ["-i", p]
fc = "".join(f"[{i}:a]atrim=0:{d:.6f},apad=whole_dur={d:.6f},asetpts=N/SR/TB[a{i}];" for i, d in enumerate(durs))
fc += "".join(f"[a{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=0:a=1[a]"
aud = os.path.join(work, "audio.m4a")
run(args + ["-filter_complex", fc, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", aud])
run(["ffmpeg", "-v", "error", "-y", "-i", vid, "-i", aud, "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest",
     "-movflags", "+faststart", out_mp4])
def parse(t):
    h, m, s = t.split(":"); s, ms = s.split(","); return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
def fmt(t):
    ms = int(round(t * 1000)); return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
cues, off = [], 0.0
for p, d in zip(files, durs):
    srt = open(os.path.splitext(p)[0] + ".srt", encoding="utf-8").read().strip()
    for blk in re.split(r"\n\s*\n", srt):
        lines = blk.strip().splitlines()
        a, b = [parse(x.strip()) for x in lines[1].split("-->")]
        cues.append((a + off, b + off, "\n".join(lines[2:])))
    off += d
with open(out_srt, "w", encoding="utf-8") as f:
    for i, (a, b, t) in enumerate(cues, 1): f.write(f"{i}\n{fmt(a)} --> {fmt(b)}\n{t}\n\n")
json.dump({"chunks": [{"file": p, "video_duration": d} for p, d in zip(files, durs)], "offsets": [sum(durs[:i]) for i in range(len(durs))],
           "expected_duration": sum(durs), "cues": len(cues), "output": out_mp4, "srt": out_srt},
          open(os.path.splitext(out_mp4)[0] + "_concat.json", "w"), ensure_ascii=False, indent=1)
print("durations", [round(d, 3) for d in durs], "total", round(sum(durs), 3), "cues", len(cues))
