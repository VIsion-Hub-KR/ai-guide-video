"""Re-OCR a mosaic-rendered video around every mask window and report readable sensitive text left over.

Usage: residual_check.py <mosaic.mp4> <masks.json> <work_dir> <ocr_bin> [margin=3] [fps=4] [full_fps=0]
With full_fps > 0 the whole video is also sampled at that rate, shifted by half a frame period.
Prints only time and kind of each residual hit (never the text itself). Exit 1 if any hit remains.
"""
import json, os, re, subprocess, sys, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sensitive_masks import spans


def extract(src, start, dur, fps, out_dir, tag):
    os.makedirs(out_dir, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src,
                    "-vf", f"fps={fps}", "-q:v", "2", os.path.join(out_dir, f"{tag}_%06d.jpg")], check=True)


def main():
    src, masks_path, work, ocr_bin = sys.argv[1:5]
    margin = float(sys.argv[5]) if len(sys.argv) > 5 else 3.0
    fps = float(sys.argv[6]) if len(sys.argv) > 6 else 4.0
    full_fps = float(sys.argv[7]) if len(sys.argv) > 7 else 0.0
    masks = json.load(open(masks_path))["masks"]
    shutil.rmtree(work, ignore_errors=True)
    frames_dir = os.path.join(work, "frames")
    starts = {}
    windows = sorted((max(0, m["start"] - margin), m["end"] + margin) for m in masks)
    merged = []
    for a, b in windows:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for i, (a, b) in enumerate(merged):
        tag = f"w{i:03d}"
        extract(src, a, b - a, fps, frames_dir, tag)
        starts[tag] = (a, fps)
    if full_fps > 0:
        extract(src, 0.5 / full_fps, 1e9, full_fps, frames_dir, "full")
        starts["full"] = (0.5 / full_fps, full_fps)
    out = os.path.join(work, "ocr.jsonl")
    subprocess.run([ocr_bin, frames_dir, out], check=True, capture_output=True)
    hits = []
    for line in open(out):
        if not line.strip():
            continue
        r = json.loads(line)
        tag, n = re.match(r"(\w+?)_(\d+)\.jpg", r["file"]).groups()
        a, f = starts[tag]
        t = a + (int(n) - 1) / f
        for l in r["lines"]:
            for kind, _, _ in spans(l["t"]):
                hits.append((round(t, 2), kind))
    n_frames = len(os.listdir(frames_dir))
    print(f"windows={len(merged)} frames={n_frames} residual_hits={len(hits)}")
    for t, kind in sorted(set(hits)):
        m, s = divmod(t, 60)
        print(f"  {int(m):02d}:{s:05.2f} {kind}")
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
