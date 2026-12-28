"""Render one edited part: CFR 30 fps, mosaic masks (source time), keep kept intervals, 3840x2160 canvas.
Single linear decode; no input seeking (the VFR source seeks inaccurately)."""
import json, subprocess, sys, os
sys.path.insert(0, os.path.dirname(__file__))

FPS, CANVAS_W, CANVAS_H = 30, 3840, 2160

def tree(ts):
    if len(ts) == 1: return ts[0]
    mid = len(ts) // 2
    return f"({tree(ts[:mid])}+{tree(ts[mid:])})"

def build(src_w, src_h, kept, masks):
    sel = tree([f"between(t,{a:.3f},{b:.3f})" for a, b in kept])
    # CFR first, then drop removed frames, then mask only the frames that remain (t is still source time)
    chain = [f"[0:v]fps={FPS},select='{sel}',format=yuv420p,setsar=1[m0]"]
    cur = "m0"; n = 0
    for mk in masks:
        if not mk.get("mask", True): continue
        x, y, w, h = mk["box"]
        X = max(0, int(x * src_w) // 2 * 2); Y = max(0, int(y * src_h) // 2 * 2)
        W = min(src_w - X, (int(w * src_w) + 3) // 2 * 2); H = min(src_h - Y, (int(h * src_h) + 3) // 2 * 2)
        if W < 8 or H < 8: continue
        bw, bh = max(2, W // 24), max(2, H // 24)
        a, b = mk["start"], mk["end"]
        n += 1
        chain.append(f"[{cur}]split[base{n}][src{n}];"
                     f"[src{n}]crop={W}:{H}:{X}:{Y},scale={bw}:{bh}:flags=area,scale={W}:{H}:flags=neighbor[mos{n}];"
                     f"[base{n}][mos{n}]overlay={X}:{Y}:enable='between(t,{a:.3f},{b:.3f})'[m{n}]")
        cur = f"m{n}"
    # optional crop of the recorded window to the guest screen (RENDER_CROP=w:h:x:y in source pixels)
    crop = os.environ.get("RENDER_CROP")
    pre = ""
    if crop:
        cw, ch, _, _ = (int(v) for v in crop.split(":"))
        pre = f"crop={crop},"
        src_w, src_h = cw, ch
    # Fit the entire guest window, including ultrawide and portrait captures.
    scale = min(CANVAS_W / src_w, CANVAS_H / src_h)
    scaled_w = max(2, round(src_w * scale / 2) * 2)
    scaled_h = max(2, round(src_h * scale / 2) * 2)
    chain.append(f"[{cur}]{pre}setpts=N/{FPS}/TB,"
                 f"scale={scaled_w}:{scaled_h}:flags=lanczos,setsar=1,"
                 f"pad={CANVAS_W}:{CANVAS_H}:(ow-iw)/2:(oh-ih)/2:color=0x111111[v]")
    return ";\n".join(chain), n

def main(src, cuts_json, part, masks_json, out, qv):
    cuts = json.load(open(cuts_json))[part]
    masks = json.load(open(masks_json)) if masks_json != "-" else []
    a0, b0 = cuts["source_start"], cuts["source_end"]
    masks = [m for m in masks if m["end"] > a0 and m["start"] < b0]
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height", "-of", "json", src], capture_output=True, text=True).stdout)
    w, h = probe["streams"][0]["width"], probe["streams"][0]["height"]
    graph, nmask = build(w, h, cuts["kept"], masks)
    gpath = out + ".filter.txt"
    open(gpath, "w").write(graph)
    # 02편(2026-12-05): 입력 탐색(-ss+-copyts)은 이 가변 프레임 원본에서 20초 넘게 어긋났다(편집 205초가 원본 +22초 화면).
    # 그래서 탐색은 쓰지 않는다. RENDER_STOP=1이면 마지막 남김 구간 3초 뒤에서 읽기를 멈추고(-to, 앞에서부터 디코딩),
    # RENDER_HW=1이면 videotoolbox로 디코딩한다.
    seek = []
    if os.environ.get("RENDER_HW"):
        seek += ["-hwaccel", "videotoolbox"]
    if os.environ.get("RENDER_STOP"):
        seek += ["-to", f"{b0 + 3:.3f}"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y", "-filter_complex_threads", "16", *seek, "-i", src,
           "-filter_complex_script", gpath, "-map", "[v]", "-an",
           "-c:v", "h264_videotoolbox", "-q:v", str(qv), "-profile:v", "high", "-tag:v", "avc1",
           "-movflags", "+faststart", out]
    print("masks", nmask, "segments", len(cuts["kept"]), "expected", round(cuts["kept_seconds"], 2), "s", flush=True)
    subprocess.run(cmd, check=True)

if __name__ == "__main__":
    main(*sys.argv[1:6], int(sys.argv[6]) if len(sys.argv) > 6 else 60)
