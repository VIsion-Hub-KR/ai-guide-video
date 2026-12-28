"""check_scraps.py 영상또는음성 [클릭시각.json]: 말을 자른 자리에 남은 'ㅊ' 같은 말조각을 찾는다.

앞뒤가 0.12초 넘게 조용한 0.15초 미만의 소리를 뽑는다. 클릭음은 두 번째 인자({"clicks": [초, ...]})로 빼 준다.
후보가 있으면 종료 코드 1. 음악을 섞기 전 소리로 검사한다. 음악이 있으면 조용한 곳이 없어 찾지 못한다.
"""
import json, subprocess, sys
import numpy as np

SR, HOP, LEVEL = 48000, 240, 4e-3


def scraps(x, clicks=()):
    e = np.array([np.sqrt((x[i:i + HOP] ** 2).mean()) for i in range(0, len(x) - HOP, HOP)])
    seg, s = [], None
    for i, on in enumerate(list(e > LEVEL) + [False]):
        if on and s is None:
            s = i
        if not on and s is not None:
            seg.append((s, i))
            s = None
    out = []
    for k, (a, b) in enumerate(seg):
        before = a - (seg[k - 1][1] if k else -99)
        after = (seg[k + 1][0] if k + 1 < len(seg) else len(e) + 99) - b
        t, d = a * HOP / SR, (b - a) * HOP / SR
        if d < .15 and before > 24 and after > 24 and not any(-.05 <= t - c <= .2 for c in clicks):
            out.append((round(t, 2), round(d, 3)))
    return out, float((e <= LEVEL).mean())


def main(src, cj=None):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    clicks = json.load(open(cj)).get("clicks", []) if cj else []
    out, quiet = scraps(np.frombuffer(raw, np.float32), clicks)
    if quiet < .01:
        print("검사 불가: 조용한 곳이 거의 없다. 음악을 섞기 전 소리를 넣는다")
        return 2
    print(f"말조각 후보 {len(out)}곳", *(f"{int(t // 60):02d}:{t % 60:05.2f}({d}초)" for t, d in out))
    return 1 if out else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:3]))
