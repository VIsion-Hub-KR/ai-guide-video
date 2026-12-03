"""check_output_marks.py <part> <plan.json> <video.mp4> <spec.py> [work_dir]
렌더된 영상에서 강조가 보이는 순간 프레임을 글자 인식하고, 칸 안에 대상 글자(spec 검색어)가 실제로 있는지 판정한다.
확대 중이면 카메라 시점으로 화면 좌표를 캔버스 좌표로 되돌린다. 그리드 상자(아이콘) 강조는 '수동'으로 남긴다.
2026-11-29: 계획 단계 OCR 검사(check_marks.py, 1초 간격 ±1.6초)는 클릭·스크롤 직후 표시를 놓쳐 출력 기준 검사를 더함."""
import json, os, re, subprocess, sys, importlib.util, difflib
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
os.makedirs(work, exist_ok=True)
ms = plan["marks"]; ts = []
for i, m in enumerate(ms):
    t = min(m["t0"] + 0.45, (m["t0"] + m["t1"]) / 2); ts.append(t)
    f = os.path.join(work, f"m{i:04d}.jpg")
    if not os.path.exists(f):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1", "-q:v", "2", f], check=True)
ocr = os.path.join(work, "ocr.jsonl")
if not os.path.exists(ocr):
    subprocess.run([os.environ.get("OCR_BIN", "ocr"), work, ocr], check=True, capture_output=True)
rows = {json.loads(l)["file"]: json.loads(l)["lines"] for l in open(ocr)}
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
    return float((a * b).sum() / d) if d > 1e-6 else (1.0 if np.abs(a - b).mean() < 6 else 0.0)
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
    if sim >= 0.6: continue
    if not isinstance(k, str): bad.append((i + 1, m["scene"], m["phrase"], round(t, 2), f"(icon) sim {sim:.2f} ref {rt}")); continue
    bx0, by0, bx1, by1 = m["box"]; pad = 12
    nk = norm(k); need = max(2, round(len(nk) * 0.6))
    ok = False
    for ln in rows.get(f"m{i:04d}.jpg", []):
        x, y, w, h = ln["b"]
        X0, Y0, X1, Y1 = vx + x * SR.W * s, vy + y * SR.H * s, vx + (x + w) * SR.W * s, vy + (y + h) * SR.H * s
        ix = min(X1, bx1 + pad) - max(X0, bx0 - pad); iy = min(Y1, by1 + pad) - max(Y0, by0 - pad)
        if ix <= 0 or iy <= 0: continue
        if lcs(nk, norm(ln["t"])) >= need: ok = True; break
    if not ok: bad.append((i + 1, m["scene"], m["phrase"], round(t, 2), f"{k} sim {sim:.2f} ref {rt}"))
print(f"marks {len(ms)} ok {len(ms) - len(bad) - len(manual)} bad {len(bad)} manual {len(manual)}")
for b in bad: print("  BAD", *b)
for b in manual: print("  MANUAL", *b)
