"""secret_scan.py <video.mp4> <work_dir> [fps=2]: 최종 영상 전체를 글자 인식해 이메일·전화번호·키 형태 문자열을 찾는다.
키 형태: 20자 이상 16진수, 40자 이상 영숫자(+/=%), sk-/xox?-/ntn_/secret_ 접두. 공개 ID(Notion 페이지 32자 16진수 등)는 사람이 판정한다."""
import json, os, re, subprocess, sys
v, work = sys.argv[1], sys.argv[2]; fps = float(sys.argv[3]) if len(sys.argv) > 3 else 2.0
ocr = os.environ.get("OCR_BIN", "ocr"); os.makedirs(work, exist_ok=True)
out = os.path.join(work, "ocr.jsonl")
if not os.path.exists(out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", v, "-vf", f"fps={fps}", "-q:v", "3", os.path.join(work, "f%05d.jpg")], check=True)
    subprocess.run([ocr, work, out], check=True, capture_output=True)
    for f in os.listdir(work):
        if f.endswith(".jpg"): os.remove(os.path.join(work, f))
pats = {"email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "phone": re.compile(r"(?:\+82[\s.-]?1[016789]|01[016789])[\s.)-]?\d{3,4}[\s.-]?\d{4}"),   # 2026-12-05: +82 국제 형식(+821011112222)을 놓쳐 sensitive_masks.py의 MOBILE과 맞춤
        "hex20": re.compile(r"\b[0-9a-f]{20,}\b"), "b64_40": re.compile(r"[A-Za-z0-9+/=%_-]{40,}"),
        "prefix": re.compile(r"\b(sk-[A-Za-z0-9]{8,}|xox[abp]-[A-Za-z0-9-]{8,}|ntn_[A-Za-z0-9]{8,}|secret_[A-Za-z0-9]{8,})")}
hits = {}
for l in open(out):
    r = json.loads(l); t = (int(r["file"][1:6]) - 1) / fps
    for ln in r["lines"]:
        for k, p in pats.items():
            for m in p.finditer(ln["t"]):
                s = m.group(0)
                if k == "b64_40" and (s.count("/") > 3 or "%2F" in s or "http" in ln["t"]): continue   # 주소 경로
                hits.setdefault((k, s[:24]), []).append(round(t, 1))
print("frames", sum(1 for _ in open(out)), "hit groups", len(hits))
for (k, s), ts in sorted(hits.items(), key=lambda x: x[1][0]):
    print(f"  {k:7} {ts[0]:8.1f}~{ts[-1]:8.1f} n={len(ts):3} {s}")
