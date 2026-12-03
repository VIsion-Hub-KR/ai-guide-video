"""Find sensitive text in OCR output and turn detections into mask spans.
Writes spans only (category, time range, box). Raw matched text is never stored."""
import json, re, sys, hashlib

PATTERNS = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"01[016789][-. ]?\d{3,4}[-. ]?\d{4}")),
    ("token", re.compile(r"(ntn_|secret_|xox[a-z]-|sk-[A-Za-z0-9]|ghp_|AIza|Bearer\s)[A-Za-z0-9_\-.]{4,}")),
    ("env", re.compile(r"\b[A-Z][A-Z0-9_]{3,}\s*=\s*\S{6,}")),
    ("number", re.compile(r"\b\d{3}-\d{2}-\d{5}\b|\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{2,4}\b|\b\d{8,}\b")),
    ("key", re.compile(r"(?=[A-Za-z0-9%+/=_-]{28,})(?=\S*[0-9])(?=\S*[A-Za-z])[A-Za-z0-9%+/=_-]{28,}")),
]
HEX32 = re.compile(r"^[0-9a-f]{32}$")
PUBLIC = re.compile(r"OpenAI OpCo|대표자|통신판매업|사업자 추가 정보")   # public corporate footers

def detections(jsonl):
    out = []
    for line in open(jsonl):
        rec = json.loads(line)
        t = int(re.search(r"(\d+)", rec["file"]).group(1))
        for ln in rec["lines"]:
            text = ln["t"]
            if PUBLIC.search(text):
                continue
            for cat, pat in PATTERNS:
                m = pat.search(text)
                if not m:
                    continue
                if cat == "key" and (HEX32.match(m.group(0)) or "/" in text and "notion" in text.lower()):
                    cat = "notion_id"           # page/database ids in URLs: listed, not masked
                box = list(ln["b"])
                url = re.search(r"((https?://)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[a-z]{2,}(:\d+)?)/", text)
                if cat != "email" and url and url.end(1) < m.start() + 1:
                    # keep the domain readable so students can follow the address; hide the rest
                    frac = max(0.0, (url.end(1) - 1) / max(1, len(text)) - 0.01)
                    box = [box[0] + box[2] * frac, box[1], box[2] * (1 - frac), box[3]]
                out.append({"t": t, "cat": cat, "box": box,
                            "h": hashlib.sha256(m.group(0).encode()).hexdigest()[:10]})
                break
    return out

def spans(dets, pad=0.006, gap=2, extend=1.0):
    dets = sorted(dets, key=lambda d: (d["cat"], d["h"], d["t"]))
    groups = []
    for d in dets:
        g = groups[-1] if groups else None
        cx, cy = d["box"][0] + d["box"][2] / 2, d["box"][1] + d["box"][3] / 2
        if g and g["cat"] == d["cat"] and g["h"] == d["h"] and d["t"] - g["t1"] <= gap \
                and abs(cx - g["cx"]) < 0.25 and abs(cy - g["cy"]) < 0.25:
            g["t1"] = d["t"]; b = g["box"]
            x0, y0 = min(b[0], d["box"][0]), min(b[1], d["box"][1])
            x1 = max(b[0] + b[2], d["box"][0] + d["box"][2]); y1 = max(b[1] + b[3], d["box"][1] + d["box"][3])
            g["box"] = [x0, y0, x1 - x0, y1 - y0]; g["cx"], g["cy"] = cx, cy; g["n"] += 1
        else:
            groups.append({"cat": d["cat"], "h": d["h"], "t0": d["t"], "t1": d["t"], "box": list(d["box"]),
                           "cx": cx, "cy": cy, "n": 1})
    res = []
    for g in groups:
        x, y, w, h = g["box"]
        res.append({"cat": g["cat"], "id": g["h"], "start": max(0, g["t0"] - extend), "end": g["t1"] + extend,
                    "box": [max(0, x - pad), max(0, y - pad), min(1, w + 2 * pad), min(1, h + 2 * pad)],
                    "samples": g["n"], "mask": g["cat"] != "notion_id"})
    return sorted(res, key=lambda r: r["start"])

if __name__ == "__main__":
    d = detections(sys.argv[1])
    s = spans(d)
    json.dump(s, open(sys.argv[2], "w"), indent=1)
    from collections import Counter
    print("detections", len(d), "spans", len(s), Counter(x["cat"] for x in s))
