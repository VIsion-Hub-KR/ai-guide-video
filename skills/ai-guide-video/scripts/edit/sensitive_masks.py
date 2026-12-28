"""Find e-mails, mobile numbers, device codes and secret values in OCR of an edited video and build mosaic masks.

Usage: sensitive_masks.py <ocr.jsonl> <fps_sampled> <out_masks.json> [manual_masks.json]
Manual masks (same schema, for text OCR cannot read) are appended as-is.
OCR frames are f_%06d.jpg extracted with fps=<fps_sampled> from the edited (3840x2160) video,
so frame n (1-based) is edit time (n-1)/fps. Boxes are normalized [x, y_top, w, h].
"""
import json, os, re, sys

EMAIL = re.compile(r"[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
MOBILE = re.compile(r"(?<![\d\w=/&?.])(?:\+82[\s.-]?1[016789]|01[016789])[\s.)-]?[\d*]{3,4}[\s.-]?\d{4}(?![\d\w])")
TOKEN = re.compile(r"(?:ntn_|secret_|xox[abprs]-|sk-)[A-Za-z0-9_-]{6,}")
ENV_ASSIGN = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\s*=\s*(\S{6,})")
SERVICE_KEY = re.compile(r"serviceKey=([^&\s]{8,})", re.I)
# OpenAI/Codex device codes such as 72NM-B3MDI (one-time, but masked anyway; OCR may add spaces at the dash)
DEVICE_CODE = re.compile(r"(?<![0-9A-Za-z])[0-9A-Z]{4}\s{0,2}-\s{0,2}[0-9A-Z]{5}(?![0-9A-Za-z])")
CANVAS_W, CANVAS_H = 3840, 2160
TIME_PAD = 1.0      # two sample intervals either side (residual check found 0.1 s edge leaks at 0.5)
BRIDGE_GAP = 5.0    # join detections of the same place across short OCR misses
BACKFILL_MAX = 3.0  # max step between samples while walking back over typing


# Per-episode exemptions (2026-12-04 설치편): SM_SKIP_EMAIL = regex of e-mails that are not personal
# (service senders, placeholders, GitHub noreply), SM_SKIP_KINDS = comma list of kinds not to mask (e.g. code).
SKIP_EMAIL = re.compile(os.environ["SM_SKIP_EMAIL"], re.I) if os.environ.get("SM_SKIP_EMAIL") else None
SKIP_KINDS = set(filter(None, os.environ.get("SM_SKIP_KINDS", "").split(",")))


def spans(text):
    """Yield (kind, start_char, end_char) of sensitive substrings in one OCR line."""
    for m in EMAIL.finditer(text):
        if SKIP_EMAIL and SKIP_EMAIL.search(m.group()):
            continue
        yield "email", m.start(), m.end()
    for m in MOBILE.finditer(text):
        yield "mobile", m.start(), m.end()
    for m in TOKEN.finditer(text):
        yield "secret", m.start(), m.end()
    for m in ENV_ASSIGN.finditer(text):
        yield "secret", m.start(1), m.end(1)
    for m in SERVICE_KEY.finditer(text):
        yield "secret", m.start(1), m.end(1)
    for m in DEVICE_CODE.finditer(text):
        if re.search(r"[0-9]", m.group()) and re.search(r"[A-Z]", m.group()):
            yield "code", m.start(), m.end()


def char_box(box, text, a, b):
    """Approximate the pixel box of characters [a, b) inside an OCR line box, padded."""
    x, y, w, h = box
    n = max(len(text), 1)
    x0 = x + w * a / n
    x1 = x + w * b / n
    pad_x = h * 1.2 + (x1 - x0) * 0.12
    pad_y = h * 0.45
    X0 = max(0, int((x0 - pad_x) * CANVAS_W))
    X1 = min(CANVAS_W, int((x1 + pad_x) * CANVAS_W))
    Y0 = max(0, int((y - pad_y) * CANVAS_H))
    Y1 = min(CANVAS_H, int((y + h + pad_y) * CANVAS_H))
    return [X0, Y0, X1 - X0, Y1 - Y0]


def overlap(a, b):
    ax1, ay1, bx1, by1 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0, min(ax1, bx1) - max(a[0], b[0]))
    ih = max(0, min(ay1, by1) - max(a[1], b[1]))
    inter = iw * ih
    return inter / max(1, min(a[2] * a[3], b[2] * b[3]))


def union(a, b):
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return [x0, y0, x1 - x0, y1 - y0]


def main():
    ocr_path, fps, out_path = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    frames = {}  # t -> list of (box_px, text) for backfill
    raw_lines = []  # (t, ocr lines)
    hits = []  # (t, kind, box, text)
    for line in open(ocr_path):
        if not line.strip():
            continue
        r = json.loads(line)
        n = int(re.search(r"f_(\d+)", r["file"]).group(1))
        t = (n - 1) / fps
        raw_lines.append((t, r["lines"]))
        frames[t] = [(char_box(l["b"], l["t"], 0, len(l["t"])), l["t"]) for l in r["lines"]]
        for l in r["lines"]:
            for kind, a, b in spans(l["t"]):
                if kind in SKIP_KINDS:
                    continue
                hits.append((t, kind, char_box(l["b"], l["t"], a, b), l["t"][a:b]))
    # E-mail IDs also appear without the domain (usernames, partial renders): mask those too.
    locals_ = {h[3].split("@")[0].lower() for h in hits if h[1] == "email" and len(h[3].split("@")[0]) >= 6}
    for t, lines in raw_lines:
        for l in lines:
            low = l["t"].lower()
            for loc in locals_:
                k = low.find(loc[:10])
                if k >= 0 and not EMAIL.search(l["t"]):
                    hits.append((t, "email", char_box(l["b"], l["t"], k, min(len(l["t"]), k + len(loc) + 1)), "id"))
    hits.sort(key=lambda h: h[0])
    tracks = []  # each: dict(kind, start, end, box, samples)
    for t, kind, box, text in hits:
        for tr in tracks:
            if tr["kind"] == kind and t - tr["end"] <= BRIDGE_GAP and overlap(tr["last_box"], box) > 0.3:
                tr["end"] = t
                tr["box"] = union(tr["box"], box)
                tr["last_box"] = box
                tr["samples"].add(text)
                break
        else:
            tracks.append({"kind": kind, "start": t, "end": t, "box": box, "last_box": box, "first_box": box, "samples": {text}})
    # Backfill: an e-mail being typed is incomplete until the domain appears.
    # Extend the start back while the same input box keeps showing non-placeholder text.
    times = sorted(frames)
    for tr in tracks:
        if tr["kind"] not in ("email", "mobile", "code"):
            continue
        i = times.index(tr["start"]) if tr["start"] in frames else None
        misses = 0
        while i is not None and i > 0 and tr["start"] - times[i - 1] <= BACKFILL_MAX and misses < 2:
            i -= 1
            near = [b for b, s in frames[times[i]] if overlap(tr["first_box"], b) > 0.3
                    and re.search(r"[A-Za-z0-9]", s) and not re.search(r"이메일|email|e-mail|아이디|휴대|전화|phone|정품|Windows", s, re.I)]
            if near:
                tr["start"] = times[i]
                misses = 0
            else:
                misses += 1
    masks = []
    for tr in tracks:
        masks.append({"kind": tr["kind"], "start": round(max(0, tr["start"] - TIME_PAD), 2),
                      "end": round(tr["end"] + TIME_PAD, 2), "box": tr["box"],
                      "n_samples": len(tr["samples"]), "samples": sorted(tr["samples"])[:6]})
    # Scrolling: when the same kind of field is seen at two positions in overlapping windows,
    # also mask the span between them so in-between scroll frames are covered.
    extra = []
    for i, a in enumerate(masks):
        for b in masks[i + 1:]:
            if a["kind"] != b["kind"] or a["kind"] == "secret":
                continue
            t0, t1 = max(a["start"], b["start"]), min(a["end"], b["end"])
            ax0, ax1, bx0, bx1 = a["box"][0], a["box"][0] + a["box"][2], b["box"][0], b["box"][0] + b["box"][2]
            x_ov = max(0, min(ax1, bx1) - max(ax0, bx0)) / max(1, min(a["box"][2], b["box"][2]))
            if t1 > t0 and x_ov > 0.5 and a["box"][1] != b["box"][1]:
                extra.append({"kind": a["kind"], "start": t0, "end": t1, "box": union(a["box"], b["box"]),
                              "n_samples": 0, "scroll_union": True})
    masks += extra
    if len(sys.argv) > 4:
        for m in json.load(open(sys.argv[4]))["masks"]:
            masks.append(dict(m, manual=True))
    json.dump({"source_ocr": ocr_path, "fps_sampled": fps, "masks": masks}, open(out_path, "w"), ensure_ascii=False, indent=1)
    by = {}
    for m in masks:
        by[m["kind"]] = by.get(m["kind"], 0) + 1
    print(out_path, len(masks), "masks", by)


if __name__ == "__main__":
    main()
