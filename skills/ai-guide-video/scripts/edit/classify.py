"""Classify each 0.25 s step: 0 static, 1 cursor-only, 2 content change. Then flag in-place animation (loading)."""
import numpy as np

STEP = 0.25

def classify(npz):
    d = np.load(npz)
    f, boxes = d["feats"], d["boxes"]
    c, k, mw, mh, cur = f[:, 1], f[:, 2], f[:, 3], f[:, 4], f[:, 5]
    cls = np.full(len(f), 2, np.int8)
    cls[c < 12] = 0
    cursor_only = (c >= 12) & (k <= 3) & (cur == k) & (c <= 900)
    cls[cursor_only] = 1
    return cls, boxes

def loading_mask(cls, boxes, win=16, max_w=140, max_h=40, min_frac=0.4):
    """Content changes confined to one small box for a whole window = in-place animation."""
    n = len(cls); out = np.zeros(n, bool)
    act = cls == 2
    for s in range(0, n - win):
        idx = np.nonzero(act[s:s + win])[0]
        if len(idx) < win * min_frac:
            continue
        b = boxes[s + idx]
        w = b[:, 2].max() - b[:, 0].min(); h = b[:, 3].max() - b[:, 1].min()
        if w <= max_w and h <= max_h:
            out[s:s + win] |= act[s:s + win]
    return out

def runs(mask, val=True):
    r = []; start = None
    for i, m in enumerate(mask):
        if m == val and start is None: start = i
        if m != val and start is not None: r.append((start, i)); start = None
    if start is not None: r.append((start, len(mask)))
    return r

def fmt(sec):
    return f"{int(sec // 60)}:{sec % 60:05.2f}"

if __name__ == "__main__":
    import sys
    cls, boxes = classify(sys.argv[1])
    load = loading_mask(cls, boxes)
    tot = len(cls) * STEP
    print("static", (cls == 0).sum() * STEP / 60, "cursor", (cls == 1).sum() * STEP / 60, "content", (cls == 2).sum() * STEP / 60, "loading-flag", load.sum() * STEP / 60, "of", tot / 60)
    lr = [(a, b) for a, b in runs(load) if (b - a) * STEP >= 3]
    print("loading runs >=3s:", len(lr))
    for a, b in sorted(lr, key=lambda x: -(x[1] - x[0]))[:25]:
        bb = boxes[a:b][cls[a:b] == 2]
        print(fmt(a * STEP), fmt(b * STEP), f"{(b-a)*STEP:.1f}s", "box", bb[:, 0].min(), bb[:, 1].min(), bb[:, 2].max(), bb[:, 3].max())
