"""check_rhythm.py scenes.jsonl [...]: 더빙을 만들기 전에 대본의 호흡을 잰다.

짧은 문장(공백 포함 24자 이하)이 3개 이상 이어지는 곳을 찾는다. 있으면 종료 코드 1.
기준값은 한 편의 두 판을 비교해 정했다. 토막 난다고 반려된 판은 36곳(평균 22자), 확인받은 판은 1곳(평균 37자)이었다.
일부러 짧게 끊은 곳은 장면에 "short_ok": true를 적는다.
"""
import json, re, sys

SHORT, RUN = 24, 3


def runs(rows):
    out, cur = [], []
    for sid, text, ok in rows + [("", "가" * 99, False)]:
        if len(text) <= SHORT and not ok:
            cur.append((sid, text))
            continue
        if len(cur) >= RUN:
            out.append(cur)
        cur = []
    return out


def main(paths):
    fail = 0
    for p in paths:
        rows = []
        for line in open(p, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                rows += [(r["id"], s.strip(), r.get("short_ok", False))
                         for s in re.split(r"(?<=[.?!])\s+", r["narration"]) if s.strip()]
        bad = runs(rows)
        fail += len(bad)
        avg = sum(len(t) for _, t, _ in rows) / max(1, len(rows))
        print(f"{p}: 문장 {len(rows)}개, 평균 {avg:.1f}자, 토막 난 곳 {len(bad)}")
        for b in bad:
            print(f"  {b[0][0]}: " + " / ".join(t for _, t in b))
    return 1 if fail else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
