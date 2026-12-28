"""build_focus.py <part> <scenes.jsonl> <spec.py> <out_focus.py>
spec: S=[(장면, 구절, OCR 검색어 또는 그리드 상자, 옵션)], 옵션 sync=마우스 도착 싱크, mark=box|circle, t=시각 힌트,
exact=줄 전체 일치, near=(x,y) 그리드 위치 힌트, evd=event 지연, nosync=표시만, ev=event 시각 직접 지정.
EVENTS=[(장면, 구절, 편집 시각, 오프셋)], ZOOMS=[(장면, 시작 구절, 끝 구절, 검색어|상자, 배율, 시각)], SKIP, MARK_END.
OCR 상자와 커서 머묾으로 SYNC·MARKS·ZOOMS를 만든다(Windows 01편 → Codex 01·02편 → 스킬 공용, 2026-12-03).
설정은 common.py(focus_parts.json). 현재 스킬 sync_render2는 SKIP·MARK_END·MOSAIC을 읽지 않는다(값이 있으면 경고)."""
import json, os, sys, importlib.util
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common as C
part, scp, specp, outp = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("s", specp); SP = importlib.util.module_from_spec(spec); spec.loader.exec_module(SP)
sc = {json.loads(l)["id"]: json.loads(l) for l in open(scp) if l.strip()}
tr = C.track(part); PAD = 4
def dwell(box, lo, hi):
    X0, Y0, X1, Y1 = C.g2t(part, box); run = None
    for o in tr:
        if not (lo <= o[0] <= hi): continue
        if X0 <= o[1] <= X1 and Y0 <= o[2] <= Y1:
            run = [o[0], o[0]] if run is None or o[0] - run[1] > 0.15 else [run[0], o[0]]
            if run[1] - run[0] >= 0.3: return run[0]
        else: run = None
    return None
def pick(sid, kw, o):
    s = sc[sid]; lo, hi = s["start"] - 1, s["end"] + 3
    if not isinstance(kw, str):
        return o.get("t", s["start"]), tuple(kw), "(box)"
    hits = C.find(part, lo, hi, kw, exact=o.get("exact", False))
    if not hits: return None
    t = o.get("t", s["start"]); nr = o.get("near")
    if nr:
        best_t = min(abs(h[0] - t) for h in hits); hits = [h for h in hits if abs(h[0] - t) <= best_t + 2.1]
        key = lambda h: abs((h[1][0] + h[1][2]) / 2 - nr[0]) + abs((h[1][1] + h[1][3]) / 2 - nr[1])
    else:
        key = lambda h: abs(h[0] - t)
    e, b, txt = min(hits, key=key)
    return e, (b[0] - PAD, b[1] - PAD, b[2] + PAD, b[3] + PAD), txt
SYNC, MARKS, ZOOMS, rep, LAST = [], [], [], [], {}
for sid, phrase, kw, o in SP.S:
    if sid not in sc: sys.exit(f"scene missing {sid}")
    if phrase not in sc[sid]["narration"]: sys.exit(f"phrase missing {sid} {phrase}")
    r = pick(sid, kw, o)
    if not r: rep.append(f"MISS ocr {sid} {phrase} [{kw}]"); continue
    e, box, txt = r; synced = False
    if o.get("sync"):
        s = sc[sid]; d = dwell(box, max(s["start"] - 0.5, LAST.get(sid, -1)), s["end"] + 5)
        if d is None: rep.append(f"NODWELL {sid} {phrase} box{box} ocr@{e}")
        else:
            SYNC.append((sid, phrase, "mouse", box, 0.1)); LAST[sid] = max(LAST.get(sid, 0), d); synced = True
            rep.append(f"sync {sid} {phrase} dwell@{d:.1f} ocr@{e} {box}")
    if o.get("mark"):
        MARKS.append((sid, phrase, box, o["mark"])); rep.append(f"mark {sid} {phrase} @{e} {box} '{txt[:24]}'")
    if (o.get("mark") or o.get("ev") is not None) and not synced and not o.get("nosync"):
        s = sc[sid]; prev = max(LAST.get(sid, 0), s["start"])
        if o.get("ev") is not None:
            ev = float(o["ev"])
        elif isinstance(kw, str):
            seen = [h[0] for h in C.find(part, s["start"] - 1, s["end"] + 3, kw, exact=o.get("exact", False))
                    if not (h[1][2] < box[0] or h[1][0] > box[2] or h[1][3] < box[1] or h[1][1] > box[3])]
            span = sorted(t for t in seen if t >= e - 6) or [e]
            first, last = span[0], span[-1]
            ev = max(first + 0.2 + o.get("evd", 0), prev + 0.6)
            if ev > last + 1.5:
                rep.append(f"  NOEVENT {sid} {phrase} span {first}-{last} prev {prev:.1f}"); continue
        else:
            ev = max(float(o.get("t", s["start"])), prev + 0.6)
        SYNC.append((sid, phrase, "event", round(ev, 2), 0.3)); LAST[sid] = ev; rep.append(f"  event {sid} {phrase} @{ev:.1f}")
for sid, phrase, t, off in getattr(SP, "EVENTS", []): SYNC.append((sid, phrase, "event", t, off))
mode = getattr(SP, 'CAMERA_MODE', 'off')
requests = getattr(SP, 'ZOOMS', [])
if mode == 'off' and (requests or getattr(SP, 'REFRAMES', [])):
    rep.append('전체 창 유지: 이전 확대·이동 설정을 적용하지 않습니다.')
for sid, p0, p1, b, z, t in (requests if mode != 'off' else []):
    if isinstance(b, str):
        r = pick(sid, b, {"t": t} if t else {})
        if not r: rep.append(f"MISS zoom {sid} {b}"); continue
        x0, y0, x1, y1 = r[1]; b = (x0 - 40, y0 - 30, x1 + 40, y1 + 30)
    ZOOMS.append((sid, p0, p1, tuple(round(v) for v in b), z))
moves = [] if mode == 'off' else list(getattr(SP, 'REFRAMES', []))
if mode not in ('guided','fixed','follow','off') or (moves and mode != 'guided'):
    sys.exit("REFRAMES는 guided에서만 사용합니다. CAMERA_MODE를 확인하세요.")
if mode == 'guided':
    for sid, p0, p1, *_ in getattr(SP, "ZOOMS", []):
        text = sc[sid]["narration"]
        if not p0 or not p1 or text.count(p0)!=1 or text.count(p1)!=1 or text.index(p1)<text.index(p0):
            sys.exit(f"확대 구절을 유일하게 지정하세요. {sid} {p0} / {p1}")
    if len(ZOOMS) != len(getattr(SP,"ZOOMS", [])):
        sys.exit("확대 대상을 확인하세요. " + " ".join(r for r in rep if "MISS zoom" in r))
    for sid, phrase in moves:
        if sc[sid]["narration"].count(phrase)!=1 or sum(m[:2]==(sid,phrase) for m in MARKS)!=1:
            sys.exit(f"이동 구절과 강조를 하나씩 지정하세요. {sid} {phrase}")
with open(outp, "w") as f:
    f.write(f'"""{part} 싱크·강조·확대 (focus_tools/build_focus.py가 {os.path.basename(specp)}와 OCR·커서 추적으로 생성). 좌표: 원본 4096폭→1000 그리드."""\n')
    f.write(f"CAMERA_MODE = {mode!r}\nREFRAMES = {moves!r}\n")
    for name, v in (("SYNC", SYNC), ("MARKS", MARKS), ("ZOOMS", ZOOMS)):
        f.write(f"{name} = [\n" + "".join(f"    {x!r},\n" for x in v) + "]\n")
    f.write(f"SKIP = {list(getattr(SP, 'SKIP', []))!r}\nMARK_END = {dict(getattr(SP, 'MARK_END', {}))!r}\n")
    if getattr(SP, "MOSAIC", None): f.write(f"MOSAIC = {SP.MOSAIC!r}\n")
for k in ("SKIP", "MARK_END", "MOSAIC"):
    if getattr(SP, k, None): rep.append(f"WARN {k}: 스킬 sync_render2가 쓰지 않는 값입니다(무시됨)")
print("\n".join(rep)); print(len(SYNC), "sync", len(MARKS), "marks", len(ZOOMS), "zooms")
