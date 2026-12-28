#!/usr/bin/env python3
"""더빙 강의에 자막을 새긴다. 글꼴·상자·끊는 기준은 lecture-multicam-edit의 두 색 자막과 같고, 혼자 말하므로 파랑만 쓴다.

text  <plan.json ...>                          더빙 원문을 장면마다 출력(문구를 나눌 때 본다)
time  W <plan.json ...>                        W/lines.txt → W/cap.json, W/cap.srt
burn  W <영상> <출력> [--from f --to f]          자막을 입힌다. 구간을 나누면 소리는 뺀다
join  <영상> <출력> <조각 ...>                   조각을 잇고 원본 소리를 그대로 붙인다
sheet W <영상> <출력.jpg> [--every n]           자막이 보이는 장면을 바둑판으로 모은다
check W <원본> <자막판> [--n 60]                 프레임 수, 그림 밀림, 밝기, 자막 누락·잔상을 본다

plan.json은 sync_render2가 구간마다 만든 계획이며 합본 순서대로 적는다.
lines.txt는 자막 한 개가 한 줄이다. 표기가 말과 다르면 `말한 글|보일 글`로 적는다(코덱스가|Codex가).
줄을 모두 이으면 더빙 원문과 같아야 한다. 다르면 멈춘다.
강조 상자가 화면 아래 자막 자리와 겹치면 그 자막만 위로 올린다.
말하는 대상이 아래쪽에 있으면 줄 끝에 `|위`를 붙인다(`말한 글|보일 글|위`).
"""
import argparse, json, os, re, subprocess as sp, sys, tempfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.expanduser("~/Library/Fonts/Paperlogy-4Regular.ttf")
SZ, PX, BH, RD, LOW, HIGH = 58, 20, 92, 14, 974, 106     # 1080p 기준: 글자, 좌우 여백, 상자 높이, 둥글기, 아래/위 가운데 y
BLUE, MAXC = (18, 46, 140, 226), 22
def die(m): sys.exit("중단: " + m)
load = lambda f: json.load(open(f, encoding="utf-8"))
key = lambda t: re.sub(r"[^0-9A-Za-z가-힣]", "", t)


def probe(f):
    s = json.loads(sp.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,time_base", "-of", "json", f]))["streams"][0]
    return s["width"], s["height"], s["r_frame_rate"], int(s["nb_frames"])


def time_(w, plans, cache):
    import narrate as NR
    P, off = [load(p) for p in plans], 0.0; fps = P[0]["fps"]; chars, marks = [], []
    for p, f in zip(P, plans):
        T = {s["id"]: s["text"] for s in p["scenes"]}; M = {}
        for sid, t in T.items():
            m = os.path.join(cache, NR.cache_key(t) + ".json")
            if not os.path.exists(m): die(f"{sid} 음성 기록이 없습니다: {m}")
            M[sid] = NR.char_times(load(m), t)
            if not M[sid][2]: die(f"{sid} 글자 시각이 없습니다. 음성을 다시 만드세요")
        for u in p["units"]:
            st, en, _ = M[u["scene"]]
            chars += [(T[u["scene"]][i], off + u["T"] + st[i] - u["cs"], off + u["T"] + en[i] - u["cs"]) for i in range(u["c0"], u["c1"]) if key(T[u["scene"]][i])]
        cam = p.get("camera") or {}; V = (cam.get("views") if isinstance(cam, dict) else None) or [[0, 0, 3840]]
        for m in p["marks"]:
            x, y, vw = V[min(len(V) - 1, int(m["t0"] * fps) + 8)]; z = 3840 / vw; marks.append((off + m["t0"], off + m["t1"], (m["box"][1] - y) * z / 2, (m["box"][3] - y) * z / 2))
        off += round(p["expected_duration"] * fps) / fps
    total = round(off * fps); L = [l.rstrip("\n").split("|") for l in open(w + "/lines.txt", encoding="utf-8") if l.strip()]; i = 0; A = []
    for l in L:
        k = key(l[0]); s = "".join(c[0] for c in chars[i:i + len(k)])
        if s != k: die(f"더빙 원문과 다릅니다. 문구 '{l[0]}' / 원문 '{s}'")
        A.append([chars[i][1], chars[i + len(k) - 1][2], (l[1] if len(l) > 1 else l[0]).strip(), "high" if len(l) > 2 else "low"]); i += len(k)
    if i != len(chars): die("빠진 말이 있습니다: " + "".join(c[0] for c in chars[i:i + 40]))
    C = [[max(0, round((a - .06) * fps)), None, t, p] for a, b, t, p in A]
    for n, c in enumerate(C):
        nx = C[n + 1][0] if n + 1 < len(C) else total; e = max(round((A[n][1] + .15) * fps), c[0] + 18); c[1] = min(total, nx if nx - e < 15 else e)
        a, b = c[0] / fps, c[1] / fps
        if any(m[0] < b and m[1] > a and m[3] > LOW - BH / 2 - 14 and m[2] < LOW + BH / 2 + 14 for m in marks): c[3] = "high"
    json.dump({"fps": fps, "frames": total, "cues": C}, open(w + "/cap.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    tc = lambda f: (lambda m: f"{m // 3600000:02}:{m // 60000 % 60:02}:{m // 1000 % 60:02},{m % 1000:03}")(round(f / fps * 1000))
    open(w + "/cap.srt", "w", encoding="utf-8").write("\n".join(f"{n + 1}\n{tc(c[0])} --> {tc(c[1])}\n{c[2]}\n" for n, c in enumerate(C)))
    n = [len(c[2]) for c in C]; d = [(c[1] - c[0]) / fps for c in C]
    print(f"자막 {len(C)}개, 글자 가운데값 {np.median(n):.0f} 최대 {max(n)}, 가장 짧은 표시 {min(d):.2f}초, 위로 올림 {sum(c[3] == 'high' for c in C)}개, 겹침 {sum(a[1] > b[0] for a, b in zip(C, C[1:]))}, 총 {total}프레임")
    print("마침표·쉼표", [c[2] for c in C if re.search(r"[,。]|\.$", c[2])]); print("22자 초과", [c[2] for c in C if len(c[2]) > MAXC]); print("0.7초 미만(앞뒤와 합칠지 확인)", [(f"{c[0] / fps:.1f}", c[2]) for c, x in zip(C, d) if x < .7])


def box(t, W):
    from PIL import Image, ImageDraw, ImageFont
    if not os.path.exists(FONT): die("Paperlogy Regular 글꼴이 없습니다: " + FONT)
    k = W / 1920; q = 2; f = ImageFont.truetype(FONT, round(SZ * k * q)); g = -1.5 * k * q; w = sum(f.getlength(c) for c in t) + g * (len(t) - 1)
    bw, bh = int(w / q + PX * 2 * k + 1) // 2 * 2, int(BH * k) // 2 * 2
    if bw > W * .98: die("자막이 화면보다 넓습니다: " + t)
    im = Image.new("RGBA", (bw * q, bh * q), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.rounded_rectangle((0, 0, bw * q - 1, bh * q - 1), RD * k * q, fill=BLUE); x = PX * k * q; y = bh * q / 2 - sum(f.getmetrics()) / 2
    for c in t: d.text((x, y), c, font=f, fill=(255, 255, 255, 255)); x += f.getlength(c) + g
    return im.resize((bw, bh), Image.LANCZOS)


def strip(t, W):
    """자막 한 줄을 화면 너비 띠(yuva420p, bt709)로"""
    from PIL import Image
    b = box(t, W); H = b.height; im = Image.new("RGBA", (W, H), BLUE[:3] + (0,)); im.paste(b, ((W - b.width) // 4 * 2, 0)); z = np.asarray(im).astype(np.float32); A = z[..., 3] / 255; q = z[..., :3]
    Y = q @ np.array([.2126, .7152, .0722], np.float32); s = lambda c: c.reshape(H // 2, 2, W // 2, 2).sum((1, 3)); d = lambda c: s(c * A) / np.maximum(s(A), 1e-3) * 224 / 255 + 128
    return b"".join(np.clip(np.round(k), 0, 255).astype(np.uint8).tobytes() for k in (16 + Y * 219 / 255, d((q[..., 2] - Y) / 1.8556), d((q[..., 0] - Y) / 1.5748), z[..., 3]))


def burn(w, src, out, a, b, crf):
    J = load(w + "/cap.json"); W, H, r, n = probe(src); fps = eval(r)
    if n != J["frames"]: die(f"영상 {n}프레임, 자막 {J['frames']}프레임. 같은 판인지 확인하세요")
    b = b or n; k = W / 1920; bh = int(BH * k) // 2 * 2; y = {p: int((c * k - bh / 2) // 2 * 2) for p, c in (("low", LOW), ("high", HIGH))}
    blank = bytes([16]) * (W * bh) + bytes([128]) * (W * bh // 2) + bytes(W * bh); up = "+".join(f"between(round(t*{fps:.6f}),{max(c[0], a) - a},{min(c[1], b) - a - 1})" for c in J["cues"] if c[3] == "high" and c[1] > a and c[0] < b) or "0"
    whole = a == 0 and b == n; tg = "range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(f"[0:v]setpts=N/({r})/TB,setparams={tg}[v];[1:v]setpts=N/({r})/TB,setparams={tg}[s];[v][s]overlay=x=0:y='if({up},{y['high']},{y['low']})':eval=frame:format=yuv420:eof_action=pass[o]")
    c = ["ffmpeg", "-v", "error", "-y", *(["-ss", f"{(a - .5) / fps:.6f}"] if a else []), "-i", src, "-f", "rawvideo", "-pix_fmt", "yuva420p", "-s", f"{W}x{bh}", "-r", r, "-i", "-", "-filter_complex_script", f.name, "-map", "[o]", *(["-map", "0:a:0", "-c:a", "copy"] if whole else ["-an"]),
         *([] if whole else ["-frames:v", str(b - a)]), "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-g", str(round(fps * 2)), "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "15360", "-r", r, "-movflags", "+faststart", out]
    p = sp.Popen(c, stdin=sp.PIPE); f0 = a
    try:
        for s, e, t, _ in J["cues"]:
            if e <= a or s >= b: continue
            s, e = max(s, a), min(e, b); [p.stdin.write(blank) for _ in range(s - f0)]; z = strip(t, W); [p.stdin.write(z) for _ in range(e - s)]; f0 = e
        for _ in range(b - f0 + 10): p.stdin.write(blank)
    except BrokenPipeError: pass
    try: p.stdin.close()
    except BrokenPipeError: pass
    code = p.wait(); os.unlink(f.name)
    if code: die("자막을 입히지 못했습니다")
    if probe(out)[3] != b - a: die(f"프레임 수가 다릅니다: {probe(out)[3]} / {b - a}")
    print(f"{a}~{b} {b - a}프레임 → {out}")


def join(src, out, parts):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f: f.write("".join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    sp.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", f.name, "-i", src, "-map", "0:v", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", out], check=True); os.unlink(f.name)
    if probe(out)[3] != probe(src)[3]: die("이은 뒤 프레임 수가 원본과 다릅니다")
    print("이음", out, probe(out))


def sheet(w, src, out, every, burned):
    """번호, 시각, 자막이 함께 보이는 바둑판. 자막이 가리는 내용이 있는지 눈으로 본다"""
    from PIL import Image, ImageDraw, ImageFont
    from concurrent.futures import ThreadPoolExecutor
    J = load(w + "/cap.json"); fps = J["fps"]; C = list(enumerate(J["cues"], 1))[::every]
    def one(x):
        n, c = x; m = (c[0] + c[1]) // 2; im = Image.frombytes("RGB", (960, 540), sp.run(["ffmpeg", "-v", "error", "-ss", f"{(m - .5) / fps:.4f}", "-i", src, "-frames:v", "1", "-vf", "scale=960:540", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout)
        if not burned: b = box(c[2], 1920); b = b.resize((b.width // 2, b.height // 2)); im.paste(b, ((960 - b.width) // 2, (LOW if c[3] == "low" else HIGH) // 2 - b.height // 2), b)
        im = im.resize((640, 360)); d = ImageDraw.Draw(im); d.rectangle((0, 0, 96, 18), fill=(0, 0, 0)); d.text((4, 2), f"{n}  {m / fps // 60:.0f}:{m / fps % 60:04.1f}", fill=(255, 255, 0), font=ImageFont.truetype(FONT, 13)); return im
    with ThreadPoolExecutor(6) as ex: I = list(ex.map(one, C))
    for k in range(0, len(I), 24):
        g = I[k:k + 24]; s = Image.new("RGB", (640 * 4, 360 * ((len(g) + 3) // 4)))
        for i, im in enumerate(g): s.paste(im, (i % 4 * 640, i // 4 * 360))
        o = out.replace(".jpg", f"_{k // 24 + 1}.jpg"); s.save(o, quality=85); print(o)


def check(w, src, out, n):
    from concurrent.futures import ThreadPoolExecutor
    J = load(w + "/cap.json"); C = J["cues"]; fps = J["fps"]; T = probe(out)[3]
    if T != probe(src)[3] or T != J["frames"]: die(f"프레임 수가 다릅니다 {probe(src)[3]} {T} {J['frames']}")
    pick = np.random.default_rng(7); J_ = sorted({*map(int, pick.integers(1, T - 3, n)), *[f + d for c in (C[i] for i in pick.integers(0, len(C), n // 3)) for f in c[:2] for d in (-1, 0) if 0 < f + d < T - 2], *[f + d for c in C if c[3] == "high" for f in (c[0], c[1]) for d in (-1, 0) if 0 < f + d < T - 2]})
    rd = lambda f, a: np.frombuffer(sp.run(["ffmpeg", "-v", "error", "-ss", f"{(a - .5) / fps:.6f}", "-i", f, "-frames:v", "1", "-vf", "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,scale=1920:1080", "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True).stdout, np.uint8).reshape(-1, 1080, 1920).astype(np.float32)
    band = {"low": slice(LOW - 40, LOW + 40), "high": slice(HIGH - 40, HIGH + 40)}
    def one(i):
        V, X = rd(src, i), rd(out, i)
        if not len(V) or not len(X): return i, "읽지 못함"
        D = X[0] - V[0]; mid = D[170:910]; e = []; c = [q for q in C if q[0] <= i < q[1]]; want = c[0][3] if c else None
        if np.abs(mid).mean() > 1.5 or abs(mid.mean()) > .8: e.append(f"그림·밝기 다름 {np.abs(mid).mean():.2f}/{mid.mean():+.2f}")
        for p, s in band.items():
            on = np.abs(D[s, 860:1060]).mean() > 12
            if on != (p == want): e.append(f"{p} 자막 " + ("없음" if p == want else "있으면 안 됨"))
        return i, ", ".join(e)
    with ThreadPoolExecutor(6) as ex: R = [r for r in ex.map(one, J_) if r[1]]
    # 원본에 색 정보가 없으면 재생기마다 다르게 읽는다. 양쪽을 bt709로 맞춰 비교한다
    print(f"표본 {len(J_)}프레임, 문제 {len(R)}"); [print("  ", f"{i / fps:.2f}초", i, m) for i, m in R[:30]]; sys.exit(1 if R else 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    a = s.add_parser("text"); a.add_argument("plans", nargs="+")
    a = s.add_parser("time"); a.add_argument("w"); a.add_argument("plans", nargs="+"); a.add_argument("--cache", required=True, help="narrate.py tts의 음성 캐시 폴더")
    a = s.add_parser("burn"); a.add_argument("w"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--from", dest="a", type=int, default=0); a.add_argument("--to", dest="b", type=int, default=0); a.add_argument("--crf", type=int, default=18)
    a = s.add_parser("join"); a.add_argument("src"); a.add_argument("out"); a.add_argument("parts", nargs="+")
    a = s.add_parser("sheet"); a.add_argument("w"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--every", type=int, default=1); a.add_argument("--burned", action="store_true", help="이미 자막을 새긴 영상")
    a = s.add_parser("check"); a.add_argument("w"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--n", type=int, default=60)
    z = p.parse_args()
    if z.c == "text": [print(f"[{q['id']}] {q['text']}\n") for f in z.plans for q in load(f)["scenes"]]
    elif z.c == "time": time_(z.w, z.plans, z.cache)
    elif z.c == "burn": burn(z.w, z.src, z.out, z.a, z.b, z.crf)
    elif z.c == "join": join(z.src, z.out, z.parts)
    elif z.c == "sheet": sheet(z.w, z.src, z.out, z.every, z.burned)
    else: check(z.w, z.src, z.out, z.n)
