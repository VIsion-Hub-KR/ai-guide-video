"""Verify an edited part: frame count, decode errors, and that sampled edit frames match the source
(proxy frames decoded linearly) at the mapped times."""
import csv, json, subprocess, sys, random
import numpy as np

def tc2s(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)

def grab(path, t, src_h, src_w):
    # output-side seek (-ss after -i) on our CFR output is exact; crop the pillarbox, scale to proxy size
    sw = round(src_w * 2160 / src_h / 2) * 2
    H = round(src_h * 640 / src_w / 2) * 2
    vf = f"crop={sw}:2160:{(3840 - sw) // 2}:0,scale=640:{H}:flags=area,format=gray"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf", vf,
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8)

def main(out, part, cut_csv, proxy, src_w, src_h, expected_frames, samples=12):
    res = {"output": out, "part": part}
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
                                    "-show_entries", "stream=width,height,nb_read_packets,avg_frame_rate:format=duration,size",
                                    "-of", "json", out], capture_output=True, text=True).stdout)
    st = pr["streams"][0]
    res.update(width=st["width"], height=st["height"], frames=int(st["nb_read_packets"]),
               fps=st["avg_frame_rate"], duration=float(pr["format"]["duration"]), size=int(pr["format"]["size"]),
               expected_frames=expected_frames)
    err = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-f", "null", "-"], capture_output=True, text=True).stderr
    res["decode_errors"] = len([l for l in err.splitlines() if l.strip()])
    H = round(src_h * 640 / src_w / 2) * 2
    fr = np.memmap(proxy, dtype=np.uint8, mode="r").reshape(-1, H, 640)
    rows = [r for r in csv.DictReader(open(cut_csv, encoding="utf-8-sig")) if r["part"] == part]
    random.seed(7); picks = sorted(random.sample(rows, min(samples, len(rows))), key=lambda r: int(r["clip"]))
    checks = []
    for r in picks:
        si, so, ei = tc2s(r["source_in"]), tc2s(r["source_out"]), tc2s(r["edit_in"])
        off = min(0.5, (so - si) / 2)
        e = grab(out, ei + off, src_h, src_w)
        if e.size != H * 640:
            checks.append({"clip": int(r["clip"]), "ok": False, "why": "size"}); continue
        e = e.reshape(H, 640).astype(np.int16)
        i = int(round((si + off) * 4))
        cand = [(float(np.abs(fr[j].astype(np.int16) - e)[21:].mean()), j / 4) for j in range(max(0, i - 2), min(len(fr), i + 3))]
        best = min(cand)
        checks.append({"clip": int(r["clip"]), "edit_t": round(ei + off, 3), "source_t": round(si + off, 3),
                       "mean_abs_diff": round(best[0], 2), "ok": best[0] < 6})
    res["boundary_checks"] = checks
    res["pass"] = (res["decode_errors"] == 0 and res["frames"] == expected_frames
                   and all(c["ok"] for c in checks) and st["width"] == 3840 and st["height"] == 2160)
    print(json.dumps(res, ensure_ascii=False))

if __name__ == "__main__":
    a = sys.argv
    main(a[1], a[2], a[3], a[4], int(a[5]), int(a[6]), int(a[7]))
