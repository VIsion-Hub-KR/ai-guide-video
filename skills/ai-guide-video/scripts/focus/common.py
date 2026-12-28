"""강조 지정 도구 공용 설정과 OCR 검색 (2026-11-29 Codex 01·02편 focus_tools를 스킬 공용으로 옮김, 2026-12-03).
실행 위치: 프로젝트의 `200 Work/나레이션/`. 다른 곳에서 실행하면 GV_NARR_DIR로 그 폴더를 준다.
편 설정: 그 폴더의 focus_parts.json (다른 경로는 GV_FOCUS_PARTS). 형식은 references/examples/focus_parts_example.json.
좌표: 원본 녹화 폭 → 가로 1000 그리드. 캔버스 = (kx*x + ox, ky*y + oy). OCR은 편집본을 ocr_step초 간격으로 인식한 결과
(b=[x,y,w,h] 0~1, 위가 0), 파일 이름 fNNNNN의 시각 = ocr_t0 + (N-1)*ocr_step.
"""
import json, os, re
SK_DUB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dub")   # sync_render2·narrate 위치
N = os.path.abspath(os.environ.get("GV_NARR_DIR", os.getcwd()))                              # 200 Work/나레이션
P = os.path.abspath(os.environ.get("GV_PROJECT_DIR", os.path.dirname(os.path.dirname(N))))    # 프로젝트 루트
_PARTS = None
def parts():
    global _PARTS
    if _PARTS is None:
        p = os.environ.get("GV_FOCUS_PARTS", os.path.join(N, "focus_parts.json"))
        if not os.path.exists(p): raise SystemExit(f"focus_parts.json 없음: {p} (references/examples/focus_parts_example.json 참고)")
        _PARTS = json.load(open(p, encoding="utf-8"))
    return _PARTS
def cfg(part):
    if part not in parts(): raise SystemExit(f"focus_parts.json에 편 {part!r} 없음")
    c = dict(parts()[part]); c.setdefault("oy", 0.0)
    c["dir"] = os.path.join(N, c.get("dir", f"더빙_{part}"))
    c["video_path"] = c["video"] if os.path.isabs(c["video"]) else os.path.join(P, c["video"])
    c["ocr_path"] = os.path.join(c["dir"], c.get("ocr", "ocr1s.jsonl"))
    c["track_path"] = os.path.join(c["dir"], c.get("track", f"track_{part}.json"))
    cx = c.get("content_x", [c["ox"], 3840 - c["ox"]])
    c["env"] = {"SR_MAP": f"{c['kx']},{c['ox']},{c['ky']},{c['oy']}", "SR_CONTENT_X": f"{cx[0]},{cx[1]}"}
    return c
_OCR = {}
def ocr(part):
    """[(편집 시각, lines)] 시각 순."""
    if part not in _OCR:
        c = cfg(part); step, t0 = float(c.get("ocr_step", 1.0)), float(c.get("ocr_t0", 0.0)); rows = []
        for l in open(c["ocr_path"]):
            r = json.loads(l); n = int(re.search(r"(\d+)", os.path.basename(r["file"])).group(1))
            t = round(t0 + (n - 1) * step, 3); rows.append((int(t) if t == int(t) else t, r["lines"]))
        _OCR[part] = sorted(rows, key=lambda x: x[0])
    return _OCR[part]
_BY_T = {}
def ocr_near(part, t):
    """시각 t를 OCR 간격으로 반올림한 칸의 줄 목록(없으면 []). 1초 간격이면 원래 dwells.py의 int(round(t))와 같다."""
    if part not in _BY_T: _BY_T[part] = {round(k, 3): v for k, v in ocr(part)}
    c = cfg(part); step, t0 = float(c.get("ocr_step", 1.0)), float(c.get("ocr_t0", 0.0))
    return _BY_T[part].get(round(t0 + round((t - t0) / step) * step, 3), [])
STRIP = " •·○O+⑨①-~>"
def find(part, t0, t1, sub, exact=False):
    """편집 시각 [t0,t1]에서 글자 검색 → [(t, grid box, text)]"""
    g = cfg(part)["gyh"]; out = []; s = sub.lower()
    for t, lines in ocr(part):
        if not (t0 <= t <= t1): continue
        for ln in lines:
            txt = ln["t"]; hit = txt.strip(STRIP).lower() == s if exact else s in txt.lower()
            if hit:
                x, y, w, h = ln["b"]
                out.append((t, (round(x * 1000), round(y * g), round((x + w) * 1000), round((y + h) * g)), txt[:60]))
    return out
def g2t(part, box, m=8):
    """grid box → cursor track(960x540) box, sync_render2.c960과 같은 계산"""
    c = cfg(part); x0, y0, x1, y1 = box
    return ((x0 * c["kx"] + c["ox"]) / 4 - m, (y0 * c["ky"] + c["oy"]) / 4 - m,
            (x1 * c["kx"] + c["ox"]) / 4 + m, (y1 * c["ky"] + c["oy"]) / 4 + m)
def t2g(part, x960, y540):
    c = cfg(part); return ((x960 * 4 - c["ox"]) / c["kx"], (y540 * 4 - c["oy"]) / c["ky"])
def track(part):
    return [o for o in json.load(open(cfg(part)["track_path"])) if o[3] < 3000]
