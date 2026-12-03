"""dwells.py <part> <scenes.jsonl> : 장면별 커서 머문 곳(편집 시각, 그리드 좌표)과 그 자리 OCR 글자."""
import json, sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
part, sp = sys.argv[1], sys.argv[2]
g = C.cfg(part)["gyh"]
tr = C.track(part); dw, run = [], None
for o in tr:
    if run and abs(o[1] - run[-1][1]) + abs(o[2] - run[-1][2]) <= 3 and o[0] - run[-1][0] <= 0.25: run.append(o)
    else:
        if run and run[-1][0] - run[0][0] >= 0.4: dw.append(run)
        run = [o]
def near(t, gx, gy):
    lines = C.ocr_near(part, t); best = []
    for ln in lines:
        x, y, w, h = ln["b"]; X0, Y0, X1, Y1 = x * 1000, y * g, (x + w) * 1000, (y + h) * g
        d = max(X0 - gx, 0, gx - X1) + max(Y0 - gy, 0, gy - Y1)
        if d < 20: best.append((round(d), ln["t"][:40], (round(X0), round(Y0), round(X1), round(Y1))))
    return sorted(best)[:2]
for s in (json.loads(l) for l in open(sp)):
    a, b = s["start"], s["end"]
    print(f"\n## {s['id']} {a:.1f}-{b:.1f} | {s.get('screen','')}")
    for r in dw:
        if a - 0.5 <= r[0][0] < b:
            gx, gy = C.t2g(part, r[0][1], r[0][2])
            print(f"  {r[0][0]:6.1f}-{r[-1][0]:6.1f} ({gx:5.0f},{gy:4.0f}) {near(r[0][0], gx, gy)}")
