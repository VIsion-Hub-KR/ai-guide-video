"""draft2spec.py <draft.jsonl>... --scenes <out_scenes.jsonl> --spec <out_spec.py> [--meta <draft_meta.json>]
하위 작성자 초안(장면 + marks/zooms)을 장면 파일과 build_focus.py용 지정서로 바꾼다. 구절이 나레이션에 없거나 겹치면 보고한다."""
import json, sys, argparse
ap = argparse.ArgumentParser(); ap.add_argument("drafts", nargs="+"); ap.add_argument("--scenes"); ap.add_argument("--spec"); ap.add_argument("--meta")
a = ap.parse_args()
rows = [json.loads(l) for p in a.drafts for l in open(p) if l.strip()]
rows.sort(key=lambda r: r["start"])
meta = json.load(open(a.meta)) if a.meta else {}
mode = meta.get("camera_mode", "off")
if mode not in ("off", "fixed", "follow", "guided"):
    ap.error("camera_mode: off, fixed, follow, guided")
S, EV, Z, rep = [], [], [], []
for prev, r in zip(rows, rows[1:]):
    if abs(prev["end"] - r["start"]) > 0.05: rep.append(f"GAP/OVERLAP {prev['id']} end {prev['end']} / {r['id']} start {r['start']}")
for r in rows:
    nar = r["narration"]
    for m in r.get("marks", []):
        ph = m["phrase"]
        if nar.count(ph) != 1: rep.append(f"PHRASE {r['id']} '{ph}' count {nar.count(ph)}"); continue
        kw = m.get("kw") or tuple(m["box_grid"])
        o = {"mark": m.get("shape", "box"), "t": float(m.get("t", r["start"]))}
        if m.get("sync"): o["sync"] = 1
        if m.get("ev") is not None: o["ev"] = float(m["ev"])
        if m.get("exact"): o["exact"] = 1
        if m.get("near"): o["near"] = tuple(m["near"])
        if m.get("nosync"): o["nosync"] = 1
        S.append((r["id"], ph, kw, o))
        he = m.get("hold_end")
        if he:
            if nar.count(he["phrase"]) < 1: rep.append(f"HOLD {r['id']} '{he['phrase']}' missing")
            else: EV.append((r["id"], he["phrase"], float(he["t"]), 0.0))
    if mode == "off":
        if r.get("zooms"):
            rep.append(f"{r['id']} · 전체 창 유지. 이전 확대 설정을 생략합니다.")
        continue
    for z in r.get("zooms", []):
        if z["p0"] not in nar or z["p1"] not in nar: rep.append(f"ZOOM {r['id']} phrase missing {z['p0']} / {z['p1']}"); continue
        Z.append((r["id"], z["p0"], z["p1"], z.get("kw") or tuple(z["box_grid"]), float(z.get("z", 1.8)), z.get("t")))
with open(a.scenes, "w") as f:
    for r in rows:
        f.write(json.dumps({k: r[k] for k in ("id", "start", "end", "screen", "action", "narration") if k in r} | {"needs_check": r.get("needs_check", [])}, ensure_ascii=False) + "\n")
# meta "events": 다른 장면 문장에 거는 멈춤 기준점 [[장면, 구절, 편집 시각, 오프셋]] (예: 장면 끝 강조 뒤 다음 장면 첫 낱말)
for sid, ph, t, off in meta.get("events", []):
    nar = next(r["narration"] for r in rows if r["id"] == sid)
    if nar.count(ph) < 1: rep.append(f"META EVENT {sid} '{ph}' missing")
    else: EV.append((sid, ph, float(t), float(off)))
with open(a.spec, "w") as f:
    f.write(f'"""강조 지정서 (draft2spec.py가 {", ".join(p.split("/")[-1] for p in a.drafts)}에서 생성)."""\n')
    f.write("S = [\n" + "".join(f" {x!r},\n" for x in S) + "]\nEVENTS = [\n" + "".join(f" {x!r},\n" for x in EV) + "]\n")
    f.write(f"CAMERA_MODE = {mode!r}\nREFRAMES = []\n")
    f.write("ZOOMS = [\n" + "".join(f" {x!r},\n" for x in Z) + "]\n")
    f.write(f"SKIP = {[tuple(x) for x in meta.get('skip', [])]!r}\nMARK_END = {{}}\n")
print(len(rows), "scenes", sum(len(r["narration"]) for r in rows), "chars", len(S), "marks", len(EV), "holds", len(Z), "zooms")
print("\n".join(rep))
