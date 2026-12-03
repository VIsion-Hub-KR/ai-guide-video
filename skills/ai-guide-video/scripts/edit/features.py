"""Per-step (0.25 s) screen-change features from a 640px grayscale 4fps proxy."""
import sys, numpy as np
from scipy import ndimage

def main(proxy, height, out):
    W, H = 640, height
    frames = np.memmap(proxy, dtype=np.uint8, mode="r").reshape(-1, H, W)
    n = len(frames)
    TOP = 21
    feats = np.zeros((n, 8), dtype=np.float32)  # t, changed, comps, maxw, maxh, ux0, uy0, ux1/uy1 packed later
    boxes = np.zeros((n, 4), dtype=np.int16)
    big = np.zeros(n, dtype=np.int32)          # pixels in components larger than cursor size
    prev = frames[0].astype(np.int16)
    struct = np.ones((3, 3), bool)
    for i in range(1, n):
        cur = frames[i].astype(np.int16)
        d = np.abs(cur - prev) >= 14
        d[:TOP] = False
        prev = cur
        c = int(d.sum())
        if c < 4:
            feats[i] = (i / 4, c, 0, 0, 0, 0, 0, 0)
            continue
        lab, k = ndimage.label(ndimage.binary_dilation(d, struct, iterations=2))
        sl = ndimage.find_objects(lab)
        ws = [s[1].stop - s[1].start for s in sl]; hs = [s[0].stop - s[0].start for s in sl]
        bigpx = 0
        cursorlike = 0
        for j, s in enumerate(sl):
            if ws[j] > 22 or hs[j] > 22:
                bigpx += int(d[s][lab[s] == j + 1].sum())
            if 20 <= hs[j] <= 48 and ws[j] <= 45:
                cursorlike += 1
        ys, xs = np.nonzero(d)
        boxes[i] = (xs.min(), ys.min(), xs.max(), ys.max())
        big[i] = bigpx
        feats[i] = (i / 4, c, k, max(ws), max(hs), cursorlike, 0, 0)
    np.savez_compressed(out, feats=feats, boxes=boxes, big=big, height=H)

if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3])
