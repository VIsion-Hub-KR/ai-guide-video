"""장면표와 대본을 검토한다. --type을 생략하면 기존 대본을 읽는다."""
import argparse
from datetime import datetime, timezone, timedelta
import importlib.util
import json
from pathlib import Path

TYPES = {"concept": "개념 설명형", "practice": "실습형", "mixed": "혼합형"}
STAGES = {"overview": "전체 흐름", "concept": "원리", "practice": "실습",
          "result": "결과 확인", "recap": "종합 복습"}


def validate(rows, kind):
    if not rows:
        raise ValueError("빈 장면표입니다.")
    if not kind:
        if any("stage" in r or "motions" in r for r in rows):
            raise ValueError("장면 설계를 검사할 --type을 선택하세요.")
        return
    seen = set()
    animated = set()
    previous = None
    result_after_practice = False
    last_start = -1
    for r in rows:
        label = str(r["id"])
        stage = r.get("stage")
        if stage not in STAGES:
            raise ValueError(f"{label} · stage를 확인하세요.")
        if r["edit"] < last_start:
            raise ValueError(f"{label} · 재생 순서가 뒤바뀌었습니다.")
        last_start = r["edit"]
        if not seen and stage != "overview":
            raise ValueError(f"{label} · 전체 흐름을 먼저 보여 주세요.")
        if stage == "practice":
            result_after_practice = False
            if kind == "concept":
                raise ValueError(f"{label} · 실제 조작이 있으면 실습형이나 혼합형을 선택하세요.")
        if stage == "result" and kind != "concept" and "practice" not in seen:
            raise ValueError(f"{label} · 실습 결과를 조작 후에 확인하세요.")
        if stage == "result":
            result_after_practice = True
        if stage == "recap" and kind != "concept" and not result_after_practice:
            raise ValueError(f"{label} · 복습 전에 실습 결과를 확인하세요.")
        changes = r.get("motions", [])
        if not isinstance(changes, list):
            raise ValueError(f"{label} · motions는 배열이어야 합니다.")
        end = 0
        for m in changes:
            if not isinstance(m, dict) or not all(isinstance(m.get(k), str) and m[k].strip()
                    for k in ("cue", "object", "before", "after")):
                raise ValueError(f"{label} · 구절, 대상, 변화 전후 상태를 채우세요.")
            if m["before"].strip() == m["after"].strip():
                raise ValueError(f"{label} · 그림의 전후 상태가 같습니다.")
            phrase = m["cue"].strip()
            text = r["narration"]
            start = text.find(phrase)
            if start < 0 or start != text.rfind(phrase) or start < end:
                raise ValueError(f"{label} · 대사에서 한 번만 나오는 구절을 순서대로 쓰세요. {phrase}")
            end = start + len(phrase)
            animated.add(stage)
        seen.add(stage)
        previous = stage
    if kind != "practice" and "concept" not in animated:
        raise ValueError("원리 장면에 그림 변화를 지정하세요.")
    if kind != "concept" and not {"practice", "result"} <= seen:
        raise ValueError("실제 조작과 결과 확인이 필요합니다.")
    if previous not in ("result", "recap"):
        raise ValueError("결과 확인이나 종합 복습으로 마치세요.")


def review(rows, kind):
    now = datetime.now(timezone(timedelta(hours=9)))
    date = now.strftime("%Y.%m.%d.") + "(" + "월화수목금토일"[now.weekday()] + ")"
    stamp = date + (" 오전 " if now.hour < 12 else " 오후 ") + f"{now.hour%12 or 12}:{now.minute:02}"
    toc = '<callout icon="/icons/list_gray.svg">\n**목차**\n\n<table-of-contents color="gray" />\n</callout>'
    if len(rows) + 2 >= 15:
        toc = toc.replace('<callout icon="/icons/list_gray.svg">', '<callout>\n<toggle>').replace('</callout>', '</toggle>\n</callout>')
    mode = TYPES.get(kind, "기존 대본")
    dur = rows[-1]["edit"] + rows[-1]["dur"]
    freeze = sum(r["freeze_s"] for r in rows)
    total = sum(r["chars"] for r in rows)
    changes = sum(len(r.get("motions", [])) for r in rows)
    status = "장면 순서와 변화 구절을 확인했습니다." if kind else "이전 형식이므로 장면 순서는 미검증입니다."
    lines = [f'''---
title: "{mode} 대본 검토"
summary: "장면별 화면과 대사, 그림 변화, 확인할 내용을 모았습니다."
tags: ["영상", "대본"]
created: "{stamp}"
updated: "{stamp}"
version: "1.0"
---
{toc}

<callout icon="📌" color="gray_bg">
**3줄 요약**
- {mode}의 장면 {len(rows)}개를 검토합니다.
- 그림 변화 {changes}개를 계획했습니다.
- {status} 렌더 후 실제 시각을 확인하세요.
</callout>

## 장면별 검토

- 대본은 {total:,}자입니다. 편집본은 {dur/60:.1f}분입니다.
- 초당 7.8자 기준으로 예상 정지 시간은 {freeze:.1f}초입니다. 예상 합계는 약 {(dur+freeze)/60:.1f}분입니다.''']
    for r in rows:
        minute, second = divmod(round(r["edit"], 1), 60)
        hold = f" · 정지 약 {r['freeze_s']:.1f}초" if r["freeze_s"] >= 1 else ""
        stage = STAGES.get(r.get("stage"), "장면")
        lines += ["", f"### {r['id']} · {stage} ({int(minute)}:{second:04.1f} · {r['dur']:.1f}초{hold})",
                  "", f"- 화면　{r['screen']}", f"- 대사　{r['narration']}"]
        for m in r.get("motions", []):
            lines += [f"- **{m['object']} · “{m['cue']}”**", f"  - {m['before']} → {m['after']}"]
        if r["needs_check"]:
            lines.append("- 확인 필요　" + " / ".join(r["needs_check"]))
    lines += ["", "## 작업로그", "", "<toggle>", f"**v1.0 · {date} · 대본 검토본 생성**",
              "", "- 장면표와 대사로 검토본을 만들었습니다.", "</toggle>", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("scenes", "draft", "jsonl", "md"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--type", choices=TYPES)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("d", args.draft)
    draft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(draft)
    rows = []
    for s in json.loads(args.scenes.read_text(encoding="utf-8")):
        text, checks = draft.N[s["id"]]
        need = len(text) / 7.8
        freeze = max(0., need + .6 - s["dur"])
        rows.append({**s, "narration": text, "needs_check": checks, "chars": len(text),
                     "speech_s": round(need, 1), "freeze_s": round(freeze, 1)})
    try:
        validate(rows, args.type)
    except ValueError as exc:
        parser.error(str(exc))
    md = review(rows, args.type)
    args.jsonl.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    args.md.write_text(md, encoding="utf-8")
    print(len(rows), "scenes", sum(r["chars"] for r in rows), "chars",
          round(sum(r["freeze_s"] for r in rows), 1), "min freeze", round((rows[-1]["edit"]+
          rows[-1]["dur"]+sum(r["freeze_s"] for r in rows))/60, 1), "min total")
    if not args.type:
        print("기존 형식으로 생성했습니다. 유형별 장면 검사는 생략했습니다.")


if __name__ == "__main__":
    main()
