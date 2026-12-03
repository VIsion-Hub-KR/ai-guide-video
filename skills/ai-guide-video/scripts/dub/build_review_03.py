"""03 대본: 장면표(scenes.json) + 초안(draft 모듈) → script jsonl + 검토 md. 말 속도 초당 7.8자."""
import json, sys, importlib.util
scenes_path, draft_path, out_jsonl, out_md = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("d", draft_path); d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
sc = json.load(open(scenes_path)); CPS = 7.8
rows = []; tot_chars = 0; tot_freeze = 0
for s in sc:
    text, checks = d.N[s["id"]]
    need = len(text) / CPS; freeze = max(0.0, need + 0.6 - s["dur"])
    rows.append({**s, "narration": text, "needs_check": checks, "chars": len(text), "speech_s": round(need, 1), "freeze_s": round(freeze, 1)})
    tot_chars += len(text); tot_freeze += freeze
end = sc[-1]["edit"] + sc[-1]["dur"]
with open(out_jsonl, "w", encoding="utf-8") as f:
    for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
def mmss(x): return f"{int(x//60)}:{x%60:04.1f}"
L = ["## 나레이션 대본 v1 — 03 Codex 메뉴 가이드", "",
     f"- 장면 {len(rows)}개, 글자 {tot_chars:,}자",
     f"- 편집본 {end/60:.1f}분 + 예상 화면 정지 {tot_freeze/60:.1f}분 = 약 {(end+tot_freeze)/60:.1f}분 (말 속도 초당 7.8자 기준)",
     "- 대상: Codex를 처음 쓰는 사람. 메뉴마다 용도, 쓰는 때, 권장 설정, 주의점을 설명",
     "- 출처: Claude 초안. '확인 필요'는 공식 문서 대조 전 표현", ""]
sec = None
for r in rows:
    L.append(f"### {r['id']} ({mmss(r['edit'])}, {r['dur']}초" + (f", 정지 약 {r['freeze_s']:.0f}초)" if r['freeze_s'] >= 1 else ")"))
    L.append(""); L.append(f"- 화면: {r['screen']}"); L.append(f"- 나레이션: {r['narration']}")
    if r["needs_check"]: L.append("- 확인 필요: " + " / ".join(r["needs_check"]))
    L.append("")
open(out_md, "w", encoding="utf-8").write("\n".join(L))
print(len(rows), "scenes", tot_chars, "chars", round(tot_freeze/60, 1), "min freeze", round((end+tot_freeze)/60, 1), "min total")
