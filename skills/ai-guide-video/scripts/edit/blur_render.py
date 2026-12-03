"""Apply Gaussian blur boxes from a masks JSON to an edited (CFR 30 fps, 3840x2160) video.
mosaic_render.py와 같은 masks 형식({"masks":[{"start","end","box":[x,y,w,h],"why"}]})을 쓰고, 픽셀 모자이크 대신 블러를 입힌다.

Usage:
  blur_render.py render  <in.mp4> <masks.json> <out.mp4> [quality=60]
  blur_render.py preview <in.mp4> <masks.json> <out_dir> <t1,t2,...>
Run with a python that has opencv (cv2) and numpy.
"""
import json, os, subprocess, sys
import numpy as np, cv2

W, H, FPS = 3840, 2160, 30
SIGMA = 28          # 4K 화면 글자(높이 약 40px)가 읽히지 않는 세기
PASSES = 2          # 같은 블러를 두 번: 테두리 번짐 없이 더 뭉갠다


def load_masks(path):
    return json.load(open(path))["masks"]


def blur(plane, x, y, w, h, sigma):
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(plane.shape[1], x + w), min(plane.shape[0], y + h)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return
    roi = plane[y0:y1, x0:x1]
    for _ in range(PASSES):
        roi = cv2.GaussianBlur(roi, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE)
    plane[y0:y1, x0:x1] = roi


def apply_yuv(buf, masks, t):
    active = [m for m in masks if m["start"] <= t <= m["end"]]
    if not active:
        return buf
    a = np.frombuffer(buf, np.uint8).copy()
    y = a[:W * H].reshape(H, W)
    u = a[W * H:W * H * 5 // 4].reshape(H // 2, W // 2)
    v = a[W * H * 5 // 4:].reshape(H // 2, W // 2)
    for m in active:
        x, yy, w, h = (int(round(c)) for c in m["box"])
        blur(y, x, yy, w, h, SIGMA)
        blur(u, x // 2, yy // 2, (w + 1) // 2, (h + 1) // 2, SIGMA / 2)
        blur(v, x // 2, yy // 2, (w + 1) // 2, (h + 1) // 2, SIGMA / 2)
    return a.tobytes()


def render(src, masks_path, out, quality="60"):
    masks = load_masks(masks_path)
    fb = W * H * 3 // 2
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"],
                           stdout=subprocess.PIPE, bufsize=fb * 4)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "h264_videotoolbox", "-q:v", quality, "-profile:v", "high",
                            "-tag:v", "avc1", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n = masked = 0
    while True:
        buf = dec.stdout.read(fb)
        if len(buf) < fb:
            break
        ob = apply_yuv(buf, masks, n / FPS)
        masked += ob is not buf
        enc.stdin.write(ob)
        n += 1
        if n % 3000 == 0:
            print(f"frames {n} blurred {masked}", flush=True)
    enc.stdin.close()
    rc = enc.wait(), dec.wait()
    print(f"done frames={n} blurred_frames={masked} rc={rc}")
    if any(rc):
        sys.exit(1)


def preview(src, masks_path, out_dir, times):
    masks = load_masks(masks_path)
    os.makedirs(out_dir, exist_ok=True)
    for t in times:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], capture_output=True, check=True).stdout
        buf = apply_yuv(raw, masks, round(t * FPS) / FPS)
        jpg = os.path.join(out_dir, f"b_{t:07.2f}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}",
                        "-i", "-", "-vf", "scale=1920:-1", "-q:v", "3", jpg], input=buf, check=True)
        print(jpg)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "render":
        render(*sys.argv[2:5], *(sys.argv[5:6] or ["60"]))
    elif mode == "preview":
        preview(sys.argv[2], sys.argv[3], sys.argv[4], [float(x) for x in sys.argv[5].split(",")])
