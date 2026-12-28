"""Tight e-mail masks from dense OCR (10 fps) of an edited 3840x2160 video (2026-12-04 설치편).
The skill's sensitive_masks.py joins moving detections with large "scroll_union" boxes; in Codex chat and result
tables that hid whole columns (versions, account names) for seconds. Here each pair of consecutive detections of the
same line gets its own short mask whose box is the union of the two positions, so only the band the e-mail line
actually sweeps is covered.

Usage: dense_masks.py <ocr_dense.jsonl> <meta.json> <fps> <out_masks.json> [extra_masks.json ...]
meta.json maps frame-name prefix (w00) to the window start (edit seconds). Frames are <prefix>_%05d.jpg.
Env SM_SKIP_EMAIL: regex of addresses that are not personal (kept visible).
"""
import json, os, re, sys

EMAIL = re.compile(r"[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# the personal address and OCR variants of its local part, also without the domain
LOCAL = re.compile(r"\S*(notion\s?act\w*|tionactu\w*|actually\.?\s?edu\w*|edu\.\s?[8B]3)\S*", re.I)
SKIP = re.compile(os.environ["SM_SKIP_EMAIL"], re.I) if os.environ.get("SM_SKIP_EMAIL") else None
W, H = 3840, 2160
LINK_DT, LINK_DY = 0.55, 260      # same line if seen again within 0.55 s and moved less than 260 px
EDGE = 0.6                         # extend first/last sighting (text may be partly drawn before OCR reads it)
GAP_FILL = 3.0                     # same place seen again within 3 s: the OCR missed it in between, keep masking


def char_box(box, text, a, b):
    x, y, w, h = box
    n = max(len(text), 1)
    x0, x1 = x + w * a / n, x + w * b / n
    pad_x = h * 1.2 + (x1 - x0) * 0.12
    pad_y = h * 0.45
    X0, X1 = max(0, (x0 - pad_x) * W), min(W, (x1 + pad_x) * W)
    Y0, Y1 = max(0, (y - pad_y) * H), min(H, (y + h + pad_y) * H)
    return [X0, Y0, X1, Y1]


def spans(text):
    out = []
    for m in EMAIL.finditer(text):
        if SKIP and SKIP.search(m.group()):
            continue
        out.append((m.start(), m.end()))
    for m in LOCAL.finditer(text):
        if SKIP and SKIP.search(m.group()):
            continue
        if not any(a <= m.start() < b for a, b in out):
            out.append((m.start(), m.end()))
    return out


def main(ocr_path, meta_path, fps, out_path, *extra):
    meta, fps = json.load(open(meta_path)), float(fps)
    dets = []
    for line in open(ocr_path):
        if not line.strip():
            continue
        r = json.loads(line)
        m = re.match(r"(w\d+)_(\d+)", r["file"])
        t = meta[m.group(1)] + (int(m.group(2)) - 1) / fps
        for ln in r["lines"]:
            for a, b in spans(ln["t"]):
                dets.append((round(t, 3), char_box(ln["b"], ln["t"], a, b), ln["t"][a:b]))
    dets.sort(key=lambda d: d[0])
    tracks = []
    for t, box, txt in dets:
        best = None
        for tr in tracks:
            pt, pb = tr[-1][0], tr[-1][1]
            if 0 < t - pt <= LINK_DT or (t == pt and False):
                xo = max(0, min(pb[2], box[2]) - max(pb[0], box[0])) / max(1, min(pb[2] - pb[0], box[2] - box[0]))
                dy = abs((pb[1] + pb[3]) / 2 - (box[1] + box[3]) / 2)
                if xo > 0.5 and dy < LINK_DY and (best is None or dy < best[0]):
                    best = (dy, tr)
        if best:
            best[1].append((t, box, txt))
        else:
            tracks.append([(t, box, txt)])
    masks = []
    def add(a, b, box, note):
        x0, y0, x1, y1 = box
        masks.append({"kind": "email", "start": round(max(0, a), 3), "end": round(b, 3),
                      "box": [int(x0), int(y0), int(x1 - x0) + 1, int(y1 - y0) + 1], "note": note})
    for tr in tracks:
        add(tr[0][0] - EDGE, tr[0][0] + 0.05, tr[0][1], "first")
        for (t0, b0, _), (t1, b1, _) in zip(tr, tr[1:]):
            u = [min(b0[0], b1[0]), min(b0[1], b1[1]), max(b0[2], b1[2]), max(b0[3], b1[3])]
            add(t0 - 0.02, t1 + 0.05, u, "pair")
        add(tr[-1][0] - 0.02, tr[-1][0] + EDGE, tr[-1][1], "last")
    # fill short OCR gaps between tracks at the same place (residual check 2026-12-04: static e-mails leaked in gaps)
    def iou_min(p, q):
        iw = max(0, min(p[2], q[2]) - max(p[0], q[0])); ih = max(0, min(p[3], q[3]) - max(p[1], q[1]))
        return iw * ih / max(1, min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1])))
    for ta in tracks:
        for tb in tracks:
            if ta is tb:
                continue
            gap = tb[0][0] - ta[-1][0]
            if 0 < gap <= GAP_FILL and iou_min(ta[-1][1], tb[0][1]) > 0.5:
                u = [min(ta[-1][1][0], tb[0][1][0]), min(ta[-1][1][1], tb[0][1][1]),
                     max(ta[-1][1][2], tb[0][1][2]), max(ta[-1][1][3], tb[0][1][3])]
                add(ta[-1][0], tb[0][0] + 0.05, u, "gap")
    for p in extra:
        d = json.load(open(p))
        masks += d["masks"] if isinstance(d, dict) else d
    json.dump({"masks": masks, "note": "dense 10fps e-mail masks + extras", "tracks": len(tracks), "detections": len(dets)},
              open(out_path, "w"), ensure_ascii=False, indent=0)
    print(f"detections {len(dets)} tracks {len(tracks)} masks {len(masks)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
