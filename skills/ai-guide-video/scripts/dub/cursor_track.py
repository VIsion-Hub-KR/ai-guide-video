"""Track the macOS arrow cursor in an edited video (960x540, 10 fps) by masked template matching.

Usage: cursor_track.py <video.mp4> <out.json> [template_dir] [tip_dx,tip_dy]   (run with a python that has opencv)
Output rows: [time s, x, y, score]; x, y = arrow tip in 960x540; score = masked SQDIFF per pixel.
Valid when score < 3000 (checked by eye 2026-11-27; misses are I-beam/hidden cursor ~8600).
Templates: cursor/ (macOS arrow, 03 edit 294.6 s, tip offset 3,3, default)
           cursor_win/ (Windows 11 VM arrow, 01 edit 0.3 s, tip offset 1,0; 01: 53% frames valid)
"""
import json, os, subprocess, sys
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "cursor")
DX, DY = (int(v) for v in (sys.argv[4] if len(sys.argv) > 4 else "3,3").split(","))
T = np.load(os.path.join(TPL, "tpl.npy")).astype(np.float32)
M = np.load(os.path.join(TPL, "tplmask.npy")).astype(np.float32)
W, H = 960, 540
p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-vf", "fps=10,scale=960:540,format=gray",
                      "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
out, k = [], 0
while True:
    b = p.stdout.read(W * H)
    if len(b) < W * H:
        break
    f = np.frombuffer(b, np.uint8).reshape(H, W).astype(np.float32)
    r = cv2.matchTemplate(f, T, cv2.TM_SQDIFF, mask=M)
    _, _, loc, _ = cv2.minMaxLoc(r)
    out.append([k / 10, int(loc[0] + DX), int(loc[1] + DY), round(float(r[loc[1], loc[0]]) / float(M.sum()), 1)])
    k += 1
json.dump(out, open(sys.argv[2], "w"))
print(len(out), "frames")
