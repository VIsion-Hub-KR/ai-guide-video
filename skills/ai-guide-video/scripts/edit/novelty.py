"""Mark content-change steps whose changed regions only repeat states seen in the last 20 s
(shimmer, spinners, hover toggles). Such steps are treated as waiting, not actions."""
import sys, numpy as np
from scipy import ndimage
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from classify import classify

LOOKBACK, STRIDE, TOL_FRAC = 80, 1, 0.04

def main(proxy, H, npz, out):
    fr = np.memmap(proxy, dtype=np.uint8, mode="r").reshape(-1, H, 640)
    d = np.load(npz); f = d["feats"]
    cls, _ = classify(npz)
    cand = np.nonzero((cls == 2) & (f[:, 1] >= 20))[0]
    novel = np.zeros(len(f), bool)
    struct = np.ones((3, 3), bool)
    for i in cand:
        cur = fr[i].astype(np.int16); prev = fr[i - 1].astype(np.int16)
        diff = np.abs(cur - prev) >= 14; diff[:21] = False
        lab, k = ndimage.label(ndimage.binary_dilation(diff, struct, iterations=2))
        sl = ndimage.find_objects(lab)
        lo = max(0, i - LOOKBACK)
        hist = fr[lo:i - 1:STRIDE].astype(np.int16) if i - 1 > lo else None
        is_novel = False
        for s in sl:
            h = s[0].stop - s[0].start; w = s[1].stop - s[1].start
            if 20 <= h <= 48 and w <= 45:        # cursor-like blob
                continue
            if hist is None or len(hist) == 0:
                is_novel = True; break
            crop = cur[s]
            frac = (np.abs(hist[:, s[0], s[1]] - crop) >= 14).mean(axis=(1, 2))
            if frac.min() > TOL_FRAC:
                is_novel = True; break
        novel[i] = is_novel
    np.save(out, novel)
    print("candidates", len(cand), "novel", int(novel.sum()))

if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4])
