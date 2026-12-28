"""check_emphasis.py plan.json [빈 구간 초=20]: 강조와 확대가 빠진 실습 구간을 찾는다.

강조가 하나도 없으면 종료 코드 1. 오래 비는 곳은 목록으로만 알린다. 그 구간의 화면을 보고, 짚을 것이 있는데
빠졌으면 넣는다. 확인받은 영상에도 결과를 지켜보는 장면처럼 20~40초 비는 곳이 있었다.
지원 형식: sync_render2.py의 plan_v*.json, 프로젝트 렌더러의 plan.json(marks가 [상자, 시작, 끝]).
"""
import json, sys


def main(path, gap=20.0):
    p = json.load(open(path, encoding="utf-8"))
    ev = []
    for m in p.get("marks", []):
        if isinstance(m, dict):
            a = m.get("start", m.get("t0", m.get("on")))
            b = m.get("end", m.get("t1", m.get("off", a)))
        else:
            n = [v for v in m if isinstance(v, (int, float)) and not isinstance(v, bool)]
            a, b = n[0], n[1]
        ev.append((float(a), float(b)))
    end = p.get("END") or max([c["end"] for c in p.get("cues", [])] + [b for _, b in ev] + [0])
    last, holes = 0.0, []
    for a, b in sorted(ev) + [(end, end)]:
        if a - last > gap:
            holes.append((last, a))
        last = max(last, b)
    f = lambda t: f"{int(t // 60):02d}:{t % 60:04.1f}"
    print(f"강조 {len(ev)}곳, 길이 {f(end)}")
    for a, b in holes:
        print(f"  화면을 볼 곳 {f(a)}~{f(b)} ({b - a:.0f}초)")
    if not ev:
        print("실패: 강조가 하나도 없다")
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 20.0))
