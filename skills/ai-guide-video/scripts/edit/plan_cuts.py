"""Build kept intervals from step classes. Output JSON per part."""
import json, sys, numpy as np
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from classify import classify, runs, STEP

STATIC_PX = 20
PRE, POST, POST_BIG, MERGE_GAP, BIG_PX = 1.5, 2.0, 3.0, 1.0, 20000

def step_events(npz):
    d = np.load(npz); f, boxes = d["feats"], d["boxes"]
    cls, _ = classify(npz)
    c = f[:, 1]
    ev = (cls == 2) & (c >= STATIC_PX)
    # thin in-place progress bars (height <= 5 px over a 4 s window) are loading, not actions
    loading = np.zeros(len(ev), bool); win = 16
    for s in range(0, len(ev) - win):
        idx = np.nonzero(ev[s:s + win])[0]
        if len(idx) < 6: continue
        b = boxes[s + idx]
        if b[:, 3].max() - b[:, 1].min() <= 5 and b[:, 2].max() - b[:, 0].min() <= 160:
            loading[s + idx] = True
    novel_path = npz.replace("_features.npz", "_novel.npy")
    novel = np.load(novel_path)
    return ev & ~loading & novel, c, loading

def kept_intervals(ev, c, start, end):
    iv = [[start, min(end, start + 2.0)], [max(start, end - 2.0), end]]
    for i in np.nonzero(ev)[0]:
        t = i * STEP
        if t < start or t >= end: continue
        post = POST_BIG if c[i] >= BIG_PX else POST
        iv.append([max(start, t - PRE), min(end, t + post)])
    iv.sort(); out = []
    for a, b in iv:
        if out and a <= out[-1][1] + MERGE_GAP: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in out]

if __name__ == "__main__":
    npz, duration, outp = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    parts = json.loads(sys.argv[4])  # {"name": [start, end]}
    ev, c, loading = step_events(npz)
    res = {}
    for name, (a, b) in parts.items():
        b = min(b, duration)
        iv = kept_intervals(ev, c, a, b)
        kept = sum(y - x for x, y in iv)
        res[name] = {"source_start": a, "source_end": b, "kept": iv, "kept_seconds": round(kept, 3),
                     "removed_seconds": round((b - a) - kept, 3), "cuts": len(iv) - 1}
        print(f"{name}: {(b-a)/60:.1f}min -> {kept/60:.1f}min, segments={len(iv)}, loading-flag={loading.sum()*STEP:.0f}s")
        long = sorted([(y - x, x, y) for x, y in iv], reverse=True)[:8]
        print("  longest kept:", [(round(l), f"{int(x//60)}:{x%60:04.1f}", f"{int(y//60)}:{y%60:04.1f}") for l, x, y in long])
    json.dump(res, open(outp, "w"), ensure_ascii=False, indent=1)
