"""check_marks.py <part> <spec.py> <focus.py>: 표시 순간(재배치된 영상의 입력 시각)에 상자 안에 검색어가 보이는지 OCR로 확인."""
import json, os, sys, importlib.util
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common as C
part, specp, fp = sys.argv[1:4]
L = lambda p, n: (lambda s: (s.loader.exec_module(m := importlib.util.module_from_spec(s)), m)[1])(importlib.util.spec_from_file_location(n, p))
SP, F = L(specp, "s"), L(fp, "f")
kw = {(s, p): (k, o) for s, p, k, o in SP.S}
pc = json.load(open(os.path.join(os.path.dirname(os.path.abspath(fp)), "plan_check.json")))
box = {(m[0], m[1]): m[2] for m in F.MARKS}; bad = 0
for (sid, ph, t0, t1), e in zip(pc["marks"], pc["fmap_at_marks"]):
    k, o = kw[(sid, ph)]; b = box[(sid, ph)]
    if not isinstance(k, str): continue
    hits = [h for h in C.find(part, e - 1.6, e + 1.6, k, exact=o.get("exact", False)) if not (h[1][2] < b[0] or h[1][0] > b[2] or h[1][3] < b[1] or h[1][1] > b[3])]
    if not hits:
        bad += 1; near = C.find(part, e - 1.6, e + 1.6, k)
        print(f"OFF {sid} {ph} out@{t0} in@{e} box{b} nearby={[(h[0], h[1]) for h in near][:3]}")
print("checked", len(pc["marks"]), "off", bad)
