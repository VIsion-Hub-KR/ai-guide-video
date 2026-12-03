"""편집본 시각 보정: 컷 계획(kept 구간) 합계로 잡은 '명목 시각'을 실제 렌더 프레임(30fps) 시각으로 바꾼다.
render.py는 구간마다 floor(b*30)-ceil(a*30)+1 프레임을 남기므로 구간 수만큼 반올림이 쌓인다(2026-12-02 Claude Code 02편: +1.17초).
장면표를 컷 합계로 계산했다면 이 보정을 거친 시각을 쓴다.

Usage: timemap.py <cuts.json> <part> [명목시각 ...]   (시각 없이 주면 명목 길이·실제 길이만 출력)
"""
import json, math, sys
FPS = 30

def _segments(cuts_path, part):
    kept = json.load(open(cuts_path))[part]["kept"]
    out = []; nom = 0.0; real = 0
    for a, b in kept:
        n = math.floor(b * FPS + 1e-9) - math.ceil(a * FPS - 1e-9) + 1
        out.append((nom, b - a, real / FPS, a))   # 명목 시작, 명목 길이, 실제 시작(초), 원본 시작
        nom += b - a; real += n
    return out, nom, real / FPS

def real_time(cuts_path, part, t):
    """명목 편집 시각 t(초) → 실제 편집본 시각(초)."""
    segs, nom_len, real_len = _segments(cuts_path, part)
    if t >= nom_len: return real_len - (nom_len - t) if t > nom_len else real_len
    for nom0, ln, real0, _ in segs:
        if t < nom0 + ln + 1e-9: return real0 + (t - nom0)
    return real_len

def length(cuts_path, part):
    return _segments(cuts_path, part)[2]

if __name__ == "__main__":
    cp, part = sys.argv[1], sys.argv[2]
    _, nom, real = _segments(cp, part)
    print(f"nominal {nom:.3f}s real {real:.3f}s diff {real - nom:+.3f}s")
    for t in sys.argv[3:]:
        print(f"{float(t):.3f} -> {real_time(cp, part, float(t)):.3f}")
