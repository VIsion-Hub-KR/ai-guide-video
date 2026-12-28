"""구간별 입력 탐색으로 덩어리 편집본을 만든다(02편, 2026-12-05).
이 원본(4096x2540, 가변 프레임, dts 중복 경고)은 처음부터 이어서 디코딩하면 fps 필터 시각이 실제 시각(패킷 pts·Codex 기록
시각·키프레임)보다 점점 늦어졌다(원본 39분에서 약 7초, 59분에서 약 22초). 짧은 구간만 디코딩하면 어긋남이 쌓이지 않으므로
남김 구간마다 `-ss a`(입력 탐색, -copyts 없음)로 프레임 N = floor(b*30)-ceil(a*30)+1 장을 뽑아 이어 붙인다.
plan의 장면 시각·rawmap 변환과 프레임 수가 같다. 가림 없음(가림은 mosaic_render로 편집본에 입힌다).
Usage: seg_render.py <src.mov> <cuts.json> <part> <out.mp4> [crop=3886:2254:105:146]"""
import json, math, os, subprocess, sys, tempfile

FPS, CW, CH = 30, 3840, 2160


def main(src, cuts_json, part, out, crop="3886:2254:105:146"):
    cw, ch, _, _ = (int(v) for v in crop.split(":"))
    sw = round(cw * CH / ch / 2) * 2
    kept = json.load(open(cuts_json))[part]["kept"]
    work = tempfile.mkdtemp(prefix=f"seg_{part}_")
    lst = os.path.join(work, "list.txt"); total = 0
    with open(lst, "w") as fl:
        for i, (a, b) in enumerate(kept):
            n = math.floor(b * FPS + 1e-9) - math.ceil(a * FPS - 1e-9) + 1
            start = math.ceil(a * FPS - 1e-9) / FPS
            seg = os.path.join(work, f"s{i:03d}.mp4")
            vf = (f"fps={FPS},crop={crop},scale={sw}:{CH}:flags=lanczos,"
                  f"pad={CW}:{CH}:(ow-iw)/2:0:color=0x111111,format=yuv420p,setsar=1")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.4f}", "-i", src, "-frames:v", str(n), "-vf", vf,
                            "-an", "-c:v", "h264_videotoolbox", "-q:v", "60", "-profile:v", "high", "-tag:v", "avc1",
                            "-r", str(FPS), seg], check=True)
            got = int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=nb_read_packets",
                                      "-of", "csv=p=0", seg], capture_output=True, text=True).stdout.strip())
            if got != n:
                sys.exit(f"segment {i} [{a},{b}] frames {got} != {n}")
            fl.write(f"file '{seg}'\n"); total += n
            print(f"{part} seg {i + 1}/{len(kept)} [{a},{b}] {n} frames", flush=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", out], check=True)
    got = int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=nb_read_packets",
                              "-of", "csv=p=0", out], capture_output=True, text=True).stdout.strip())
    print(f"{part} done frames {got} expected {total}")
    if got != total:
        sys.exit(1)


if __name__ == "__main__":
    main(*sys.argv[1:])
