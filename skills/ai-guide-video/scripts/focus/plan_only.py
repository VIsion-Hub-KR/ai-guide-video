"""plan_only.py <part> <scenes.jsonl> <focus.py>: sync_render2 계획만 계산(렌더 없음). 길이·정지·쉼·note를 보고
focus.py 옆에 plan_check.json(check_marks.py 입력)을 쓴다. 스킬 dub/sync_render2.py를 쓴다(Windows 01편 방식, 2026-12-03 공용화).
2.5초 넘는 쉼은 그 앞 화면을 설명하는 문장을 대본에 보태 메운다."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common as C
part, scp, fp = sys.argv[1:4]; c = C.cfg(part); os.environ.update(c["env"])
for k in ("video_path", "track_path"):
    if not os.path.exists(c[k]): sys.exit(f"{k} 없음: {c[k]} (focus_parts.json 확인)")
sys.path.insert(0, C.SK_DUB)
import sync_render2 as S2, narrate as NR
scenes = [json.loads(l) for l in open(scp) if l.strip()]
focus, cur = S2.load(fp), S2.Cursor(c["track_path"])
n = int(NR.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets",
                "-of", "csv=p=0", c["video_path"]]).stdout.strip())
log = []; units = S2.sentence_units(scenes, os.path.join(C.N, "cache")); S2.layout(units)
pts = S2.build_sync(scenes, units, focus, cur, log); ctrl, total = S2.plan(units, pts, n, log)
fmap = S2.frame_map(ctrl, total); marks = S2.plan_marks(units, focus, scenes)
cam = S2.plan_zooms(units, focus, scenes, fmap, cur.tr, marks)
if isinstance(cam, dict):
    log.extend(cam.get("notes", []))
    print(cam["mode"], cam["tracked_frames"], "tracked frames;", cam["untracked_windows"], "windows without cursor")
holds = sum(1 for a, b in zip(fmap, fmap[1:]) if b == a) / S2.FPS
pauses = [(u["scene"], round(u["pause"], 1)) for u in units if u["pause"] > 0.05]
print(f"total {total:.1f}s held {holds:.1f}s audio_end {units[-1]['end']:.1f}s pauses {len(pauses)} sum {sum(p for _, p in pauses):.1f}s")
for u in units:
    if u["pause"] > 2.5: print(f"  pause {u['pause']:.1f} {u['scene']} @{u['T']:.0f} '{u['text'][u['c0']:u['c0'] + 30]}'")
for l in log: print("note:", l)
json.dump({"camera_review": {k: cam[k] for k in ("mode","notes","decisions") if k in cam} if isinstance(cam,dict) else {},
           "marks": [(m["scene"], m["phrase"], round(m["t0"], 2), round(m["t1"], 2)) for m in marks],
           "fmap_at_marks": [round(float(fmap[min(int((m["t0"] + 0.4) * S2.FPS), len(fmap) - 1)]), 2) for m in marks],
           "sync": [(q["scene"], q.get("phrase"), round(q["e"], 2)) for q in pts]},
          open(os.path.join(os.path.dirname(os.path.abspath(fp)), "plan_check.json"), "w"), ensure_ascii=False, indent=0)
