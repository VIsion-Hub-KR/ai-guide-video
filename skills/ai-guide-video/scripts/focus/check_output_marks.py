"""check_output_marks.py <part> <plan.json> <video.mp4> <spec.py> [work_dir]
렌더된 영상에서 강조가 보이는 순간 프레임을 글자 인식하고, 칸 안에 대상 글자(spec 검색어)가 실제로 있는지 판정한다.
확대 중이면 카메라 시점으로 화면 좌표를 캔버스 좌표로 되돌린다. 그리드 상자(아이콘) 강조는 '수동'으로 남긴다.
2026-11-29: 계획 단계 OCR 검사(check_marks.py, 1초 간격 ±1.6초)는 클릭·스크롤 직후 표시를 놓쳐 출력 기준 검사를 더함."""
import hashlib, math, json, os, re, subprocess, sys, importlib.util, difflib
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common as C
part, planp, video, specp = sys.argv[1:5]
work = sys.argv[5] if len(sys.argv) > 5 else os.path.splitext(planp)[0] + "_markcheck"
os.environ.update(C.cfg(part)["env"]); sys.path.insert(0, C.SK_DUB)
import sync_render as SR
spec = importlib.util.spec_from_file_location("s", specp); SP = importlib.util.module_from_spec(spec); spec.loader.exec_module(SP)
kw = {(s, p): k for s, p, k, o in SP.S}
opt = {(s, p): o for s, p, k, o in SP.S}
VID = C.cfg(part)["video_path"]
plan = json.load(open(planp)); cam = plan.get("camera") or [[0.0, [0, 0, SR.W], [0, 0, SR.W]]]
# Never reuse an OCR result from a previous export or focus plan.
key = hashlib.sha256(b'completed-pen-v1')
for path in (video, planp):
    with open(path, 'rb') as src:
        for block in iter(lambda: src.read(1024*1024), b''):
            key.update(block)
work = os.path.join(work, key.hexdigest()[:24])
os.makedirs(work, exist_ok=True)
ms = plan["marks"]; ts = []
for i, m in enumerate(ms):
    kind = m.get("pen_layout", [m.get("shape", "row")])[0]
    start = math.ceil(m["t0"] * SR.FPS)
    stop = math.floor(m["t1"] * SR.FPS)
    if m.get("gone_at") is not None:
        stop = min(stop, round(m["gone_at"] * SR.FPS)-1)
    if stop < start:
        sys.exit(f"강조 프레임 누락 {i+1}")
    # Seek by integer frame. A rounded millisecond timestamp can pick the next frame.
    number = min(stop, start + (18 if kind == "circle" else 22))
    t = number / SR.FPS
    ts.append(t)
    f = os.path.join(work, f"m{i:04d}.jpg")
    if not os.path.exists(f) or not os.path.getsize(f):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0,t-0.25/SR.FPS):.9f}", "-i", video, "-frames:v", "1", "-q:v", "2", f], check=True)
ocr = os.path.join(work, "ocr.jsonl")
if not os.path.exists(ocr) or not os.path.getsize(ocr):
    subprocess.run([os.environ.get("OCR_BIN", "ocr"), work, ocr], check=True, capture_output=True)
rows = {json.loads(l)["file"]: json.loads(l)["lines"] for l in open(ocr)}
if len(rows) != len(ms):
    sys.exit(f"검수 이미지 수 불일치 {len(rows)} / {len(ms)}")
norm = lambda s: re.sub(r"[\s'\"‘’“”.,·•:;!?()\[\]<>~\-_/|]+", "", s).lower()
def lcs(a, b):
    return difflib.SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b)).size
def gray(path_or_video, t=None, box=None, view=None):
    """캔버스 상자 영역의 회색 화소(64x24로 맞춤). view=(vx,vy,vw)면 출력 프레임 좌표로 바꿔 자른다."""
    from PIL import Image
    if t is None: im = Image.open(path_or_video)
    else:
        b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path_or_video, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        import io; im = Image.open(io.BytesIO(b))
    x0, y0, x1, y1 = box
    if view:
        vx, vy, vw = view; z = SR.W / vw
        x0, y0, x1, y1 = (x0 - vx) * z, (y0 - vy) * z, (x1 - vx) * z, (y1 - vy) * z
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2; hw, hh = max(8, (x1 - x0) / 2 - 4), max(6, (y1 - y0) / 2 - 4)
    c = im.convert("L").crop((int(cx - hw), int(cy - hh), int(cx + hw), int(cy + hh))).resize((64, 24))
    return np.asarray(c, np.float32)
def ncc(a, b):
    a, b = a - a.mean(), b - b.mean(); d = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / d) if d > 1e-6 else 0.0
def ref_time(m):
    k = kw.get((m["scene"], m["phrase"])); o = opt.get((m["scene"], m["phrase"]), {}); t = o.get("t", 0)
    if isinstance(k, str):
        hits = C.find(part, t - 6, t + 6, k, exact=o.get("exact", False))
        if hits: return min(hits, key=lambda h: abs(h[0] - t))[0]
    return t
bad, manual = [], []
for i, (m, t) in enumerate(zip(ms, ts)):
    k = kw.get((m["scene"], m["phrase"]))
    vx, vy, vw = SR.view_at(cam, t); s = vw / SR.W
    rt = ref_time(m)
    sim = ncc(gray(os.path.join(work, f"m{i:04d}.jpg"), box=m["box"], view=(vx, vy, vw)), gray(VID, rt, m["box"]))
    if sim >= 0.6 and not isinstance(k, str): continue
    if not isinstance(k, str): bad.append((i + 1, m["scene"], m["phrase"], round(t, 2), f"(icon) sim {sim:.2f} ref {rt}")); continue
    bx0, by0, bx1, by1 = m["box"]; pad = 12
    nk = norm(k)
    ok = False
    uncertain = False
    for ln in rows.get(f"m{i:04d}.jpg", []):
        x, y, w, h = ln["b"]
        X0, Y0, X1, Y1 = vx + x * SR.W * s, vy + y * SR.H * s, vx + (x + w) * SR.W * s, vy + (y + h) * SR.H * s
        # Reject a neighbouring line even when a few border pixels intersect.
        if not (by0 <= (Y0 + Y1) / 2 <= by1 and Y0 >= by0-pad and Y1 <= by1+pad):
            continue
        text = norm(ln["t"])
        if not nk or not text or X1 <= bx0 or X0 >= bx1:
            continue
        if nk not in text:
            uncertain |= lcs(nk, text) >= max(1, round(len(nk)*0.6))
            continue
        # OCR returns a line, not glyph coordinates. A partial line needs review.
        if X0 < bx0-pad or X1 > bx1+pad:
            uncertain = True
            continue
        ok = True
        break
    if not ok:
        target = manual if uncertain else bad
        target.append((i + 1, m["scene"], m["phrase"], round(t, 2), f"{k} sim {sim:.2f} ref {rt}"))
print(f"marks {len(ms)} ok {len(ms) - len(bad) - len(manual)} bad {len(bad)} manual {len(manual)}")
for b in bad: print("  BAD", *b)
for b in manual: print("  MANUAL", *b)
if bad or manual:
    sys.exit(1)
