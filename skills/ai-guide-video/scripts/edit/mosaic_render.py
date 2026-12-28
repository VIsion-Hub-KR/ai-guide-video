"""Apply pixel mosaics from a masks JSON to an edited (CFR 30 fps, 3840x2160) video.

Usage:
  mosaic_render.py render  <in.mp4> <masks.json> <out.mp4> [quality=65]
  mosaic_render.py preview <in.mp4> <masks.json> <out_dir> <t1,t2,...>
Frames pass through untouched unless a mask is active (start <= t <= end).
"""
import json, os, subprocess, sys
import numpy as np

W, H, FPS = 3840, 2160, 30
BLOCK = 36  # luma block size in pixels; text is unreadable at this size


def load_masks(path):
    return [m for m in json.load(open(path))["masks"]]


def pixelate(plane, x, y, w, h, block):
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(plane.shape[1], x + w), min(plane.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    for by in range(y0, y1, block):
        for bx in range(x0, x1, block):
            cell = plane[by:min(by + block, y1), bx:min(bx + block, x1)]
            cell[...] = cell.mean()


def apply_yuv(buf, masks, t):
    active = [m for m in masks if m["start"] <= t <= m["end"]]
    if not active:
        return buf
    a = np.frombuffer(buf, np.uint8).copy()
    y = a[:W * H].reshape(H, W)
    u = a[W * H:W * H * 5 // 4].reshape(H // 2, W // 2)
    v = a[W * H * 5 // 4:].reshape(H // 2, W // 2)
    for m in active:
        x, yy, w, h = m["box"]
        pixelate(y, x, yy, w, h, BLOCK)
        pixelate(u, x // 2, yy // 2, (w + 1) // 2, (h + 1) // 2, BLOCK // 2)
        pixelate(v, x // 2, yy // 2, (w + 1) // 2, (h + 1) // 2, BLOCK // 2)
    return a.tobytes()


def render(src, masks_path, out, quality="65"):
    masks = load_masks(masks_path)
    frame_bytes = W * H * 3 // 2
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"],
                           stdout=subprocess.PIPE, bufsize=frame_bytes * 4)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "h264_videotoolbox", "-q:v", quality, "-profile:v", "high",
                            "-tag:v", "avc1", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n = masked = 0
    while True:
        buf = dec.stdout.read(frame_bytes)
        if len(buf) < frame_bytes:
            break
        t = n / FPS
        out_buf = apply_yuv(buf, masks, t)
        masked += out_buf is not buf
        enc.stdin.write(out_buf)
        n += 1
        if n % 3000 == 0:
            print(f"frames {n} masked {masked}", flush=True)
    enc.stdin.close()
    rc = enc.wait(), dec.wait()
    print(f"done frames={n} masked_frames={masked} rc={rc}")
    if any(rc):
        sys.exit(1)


def preview(src, masks_path, out_dir, times):
    masks = load_masks(masks_path)
    os.makedirs(out_dir, exist_ok=True)
    for t in times:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], capture_output=True, check=True).stdout
        frame_t = round(t * FPS) / FPS
        buf = apply_yuv(raw, masks, frame_t)
        jpg = os.path.join(out_dir, f"p_{t:07.2f}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}",
                        "-i", "-", "-vf", "scale=1920:-1", "-q:v", "3", jpg], input=buf, check=True)
        print(jpg)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "render":
        render(*sys.argv[2:5], *(sys.argv[5:6] or ["65"]))
    elif mode == "preview":
        preview(sys.argv[2], sys.argv[3], sys.argv[4], [float(x) for x in sys.argv[5].split(",")])
