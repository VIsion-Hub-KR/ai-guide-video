"""GitHub 인증 코드(8자리 숫자) 촘촘한 가림 (02편 덩어리 D).
dense_codes.py <edit.mp4> <t0> <t1> <work_dir> <ocr_bin> <out_masks.json>
편집본 [t0,t1]을 5fps로 글자 인식 → 8자리 숫자(띄어 쓴 것 포함)와 코드가 들어간 명령 줄을 찾아,
이어진 두 검출마다 두 위치를 합친 짧은 상자(앞뒤 0.3초)를 만든다. 오른쪽 Codex 영역만 대상(왼쪽 Gmail은 수동 가림).
출력 상자는 캔버스 픽셀 [x,y,w,h] (mosaic_render 형식). 값은 출력하지 않는다."""
import json, os, re, subprocess, sys

FPS = 5
CODE = re.compile(r"(?<!\d)\d(?:\s?\d){7}(?!\d)")
PAD_T, PAD_X, PAD_Y = 0.3, 14, 10


def main(src, t0, t1, work, ocr_bin, out):
    t0, t1 = float(t0), float(t1)
    fr = os.path.join(work, "dense_codes"); os.makedirs(fr, exist_ok=True)
    for f in os.listdir(fr):
        os.remove(os.path.join(fr, f))
    subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", src, "-vf", f"fps={FPS}",
                    "-q:v", "2", os.path.join(fr, "d_%05d.jpg")], check=True)
    oj = os.path.join(work, "dense_codes.jsonl")
    subprocess.run([ocr_bin, fr, oj], check=True, capture_output=True)
    dets = []
    for l in open(oj):
        r = json.loads(l); n = int(re.search(r"(\d+)", r["file"]).group(1)); t = t0 + (n - 1) / FPS
        for ln in r["lines"]:
            x, y, w, h = ln["b"]
            if x < 0.5:   # 왼쪽 브라우저(Gmail)는 수동 가림이 덮는다
                continue
            if CODE.search(ln["t"]):
                dets.append((round(t, 2), [int(x * 3840) - PAD_X, int(y * 2160) - PAD_Y, int(w * 3840) + 2 * PAD_X, int(h * 2160) + 2 * PAD_Y]))
    dets.sort()
    masks = []
    for t, b in dets:
        masks.append({"kind": "code", "start": round(t - PAD_T, 2), "end": round(t + PAD_T, 2), "box": b})
    # 이어진 검출(0.25초 간격 이내)끼리는 두 위치를 합친 상자를 그 사이에 더한다(스크롤 이동 구간)
    for (ta, ba), (tb, bb) in zip(dets, dets[1:]):
        if 0 < tb - ta <= 1.0 / FPS + 0.05 and abs((ba[0] + ba[2] / 2) - (bb[0] + bb[2] / 2)) < 400:
            x0, y0 = min(ba[0], bb[0]), min(ba[1], bb[1]); x1 = max(ba[0] + ba[2], bb[0] + bb[2]); y1 = max(ba[1] + ba[3], bb[1] + bb[3])
            masks.append({"kind": "code", "start": ta, "end": tb, "box": [x0, y0, x1 - x0, y1 - y0], "bridge": True})
    json.dump({"masks": masks, "detections": len(dets)}, open(out, "w"), indent=0)
    print(f"frames {sum(1 for _ in open(oj))} detections {len(dets)} masks {len(masks)} span {dets[0][0] if dets else '-'}~{dets[-1][0] if dets else '-'}")


if __name__ == "__main__":
    main(*sys.argv[1:7])
