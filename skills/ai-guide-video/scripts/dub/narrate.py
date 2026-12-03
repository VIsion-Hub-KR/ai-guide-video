"""Build a narrated version of an edited lecture video (ElevenLabs voice + freezes + SRT + checks).

Usage:
  narrate.py tts    <scenes.jsonl> <part> <cache_dir>
  narrate.py build  <scenes.jsonl> <part> <video.mp4> <cache_dir> <out_dir> <version>
  narrate.py verify <out_dir> <version>

part: scene id prefix such as "01". All paths absolute. The API key comes from the macOS
keychain item "elevenlabs-api-key" and is never printed or written.
Rn tags mark the test conditions this pipeline was tuned on (R1-R24; no music).
"""
import base64, difflib, hashlib, json, os, re, subprocess, sys, urllib.error, urllib.request

VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "")   # your ElevenLabs voice (a professional voice clone works best)
MODEL_ID = os.environ.get("ELEVENLABS_MODEL_ID", "eleven_v4")
SEED = 20261127                          # R15: same text -> same delivery as far as the API allows
OUTPUT_FORMAT = "mp3_44100_128"
FPS = 30
LEAD = 0.3     # silence between scene start and narration start (s)
TAIL = 0.4     # silence kept after narration before the next scene (s)
SUB_MAX_CHARS = 36   # R2
SUB_MAX_SEC = 5.0    # R2
LOUDNESS = "I=-14:TP=-1.5:LRA=11"   # R7
WHISPER_MODEL = os.path.expanduser("~/.cache/whisper/models/ggml-large-v3-turbo.bin")
SPELLING = {"코덱스": "Codex", "슬랙": "Slack", "노션": "Notion", "챗지피티": "ChatGPT",
            "챗GPT": "ChatGPT", "크롬": "Chrome", "구글": "Google",
            "클로드": "Claude", "깃허브": "GitHub", "지메일": "Gmail"}   # R5 (Claude 가이드 2026-12-02 추가)


def run(cmd, **kw):
    opts = {"stdin": subprocess.DEVNULL, "capture_output": True, "text": True}
    opts.update(kw)
    return subprocess.run(cmd, **opts)


def scenes_of(path, part):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    return [r for r in rows if r["id"].startswith(part + "-") and r.get("narration")]


def cache_key(text):
    spec = {"text": text, "voice": VOICE_ID, "model": MODEL_ID, "seed": SEED, "fmt": OUTPUT_FORMAT}
    return hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def api_key():
    if not VOICE_ID:
        sys.exit("set ELEVENLABS_VOICE_ID to your ElevenLabs voice id")
    if os.environ.get("ELEVENLABS_API_KEY"):
        return os.environ["ELEVENLABS_API_KEY"]
    r = run(["security", "find-generic-password", "-a", os.environ["USER"], "-s", "elevenlabs-api-key", "-w"])
    if r.returncode != 0:
        sys.exit("keychain item elevenlabs-api-key not found")
    return r.stdout.strip()


def duration(path, stream=None):
    cmd = ["ffprobe", "-v", "error"]
    if stream:
        cmd += ["-select_streams", stream, "-show_entries", "stream=duration"]
    else:
        cmd += ["-show_entries", "format=duration"]
    return float(run(cmd + ["-of", "csv=p=0", path]).stdout.strip().splitlines()[0])


# ---------- tts (R1, R14, R15) ----------
def cmd_tts(scenes_path, part, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    key = None
    for s in scenes_of(scenes_path, part):
        k = cache_key(s["narration"])
        mp3, meta = os.path.join(cache_dir, k + ".mp3"), os.path.join(cache_dir, k + ".json")
        if os.path.exists(mp3) and os.path.exists(meta):
            print(f"{s['id']} cached")
            continue
        key = key or api_key()
        body = json.dumps({"text": s["narration"], "model_id": MODEL_ID, "seed": SEED}).encode()
        req = urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps?output_format={OUTPUT_FORMAT}",
            data=body, headers={"xi-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as f:
                resp = json.load(f)
        except urllib.error.HTTPError as e:
            try:
                detail = json.load(e).get("detail")
            except Exception:
                detail = None
            sys.exit(f"{s['id']} http={e.code} {detail.get('status') if isinstance(detail, dict) else str(detail)[:160]}")
        open(mp3, "wb").write(base64.b64decode(resp["audio_base64"]))
        json.dump({"id": s["id"], "text": s["narration"], "voice": VOICE_ID, "model": MODEL_ID, "seed": SEED,
                   "alignment": resp.get("alignment")}, open(meta, "w"), ensure_ascii=False)
        print(f"{s['id']} generated chars={len(s['narration'])} sec={duration(mp3):.2f}")


# ---------- build (R6, R7, R16, R2-R5) ----------
def char_times(meta, text):
    """Start/end time of every character of text, from the API alignment (fallback: proportional)."""
    al = meta.get("alignment") or {}
    chars = al.get("characters") or []
    if "".join(chars) == text:
        return al["character_start_times_seconds"], al["character_end_times_seconds"], True
    total = al.get("character_end_times_seconds", [0])[-1] if chars else 0
    n = max(len(text), 1)
    return [total * i / n for i in range(n)], [total * (i + 1) / n for i in range(n)], False


def split_cues(text):
    """Split narration into subtitle pieces: sentence ends first, then commas, then spaces (R2, R3)."""
    pieces, out = re.split(r"(?<=[.?!])\s+", text.strip()), []
    for p in pieces:
        while len(p) > SUB_MAX_CHARS:
            # comma first, then the space nearest the middle; never cut past the line limit
            # both parts keep at least 8 characters; "29,000" is not a comma break
            ok = lambda i: 8 <= i <= SUB_MAX_CHARS and len(p) - i >= 8
            commas = [i + 1 for i in range(len(p) - 1) if p[i] == "," and p[i + 1] == " " and ok(i + 1)]
            spaces = [i for i in range(len(p)) if p[i] == " " and ok(i)]
            # prefer breaks after a clause ending (…면 / …고 / …서 …) so a noun and its word stay together
            clause = [i for i in spaces if p[i - 1] in "면고서며데만니요다"]
            pool = commas or clause or spaces
            cut = min(pool, key=lambda i: abs(i - len(p) / 2)) if pool else SUB_MAX_CHARS
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def cmd_build(scenes_path, part, video, cache_dir, out_dir, version):
    os.makedirs(out_dir, exist_ok=True)
    scenes = scenes_of(scenes_path, part)
    n_frames = int(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                        "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", video]).stdout.strip())
    plan, inserted = [], 0
    for s in scenes:
        k = cache_key(s["narration"])
        mp3, meta = os.path.join(cache_dir, k + ".mp3"), json.load(open(os.path.join(cache_dir, k + ".json")))
        dur = duration(mp3)
        need = max(0.0, LEAD + dur + TAIL - (s["end"] - s["start"]))
        n_freeze = int(round(need * FPS + 0.4999))
        last_frame = min(n_frames - 1, int(round(s["end"] * FPS)) - 1)
        fa = min(last_frame, max(int(round(s["start"] * FPS)), int(round((s.get("freeze_at") or s["end"]) * FPS))))
        out_start = s["start"] + inserted / FPS          # scene start in output time
        plan.append({"id": s["id"], "mp3": mp3, "meta": meta, "dur": dur, "freeze_frame": fa,
                     "freeze_frames": n_freeze, "out_start": out_start, "narr_start": out_start + LEAD})
        inserted += n_freeze
    total_frames = n_frames + inserted
    total = total_frames / FPS

    # video: repeat one frame per freeze (frame-exact, single decode)
    chain, offset = [], 0
    for p in plan:
        if p["freeze_frames"]:
            chain.append(f"loop=loop={p['freeze_frames']}:size=1:start={p['freeze_frame'] + offset}")
            offset += p["freeze_frames"]
    vf = ",".join(chain + [f"setpts=N/({FPS}*TB)"])
    silent = os.path.join(out_dir, f"_video_v{version}.mp4")
    r = run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf", vf, "-an", "-r", str(FPS),
             "-c:v", "h264_videotoolbox", "-q:v", "65", "-pix_fmt", "yuv420p", silent])
    if r.returncode:
        sys.exit("video render failed: " + r.stderr[-400:])

    # audio: place each clip, then two-pass loudness normalization (no music, decision 2026-11-27)
    inputs, filt = [], []
    for i, p in enumerate(plan):
        inputs += ["-i", p["mp3"]]
        filt.append(f"[{i}:a]aresample=48000,adelay=delays={int(round(p['narr_start'] * 1000))}:all=1[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(plan)))
    filt.append(f"{mix}amix=inputs={len(plan)}:normalize=0:dropout_transition=0,apad=whole_dur={total:.3f},"
                f"atrim=0:{total:.3f}[mix]")
    raw = os.path.join(out_dir, f"_narration_raw_v{version}.wav")
    r = run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[mix]",
             "-ac", "1", "-ar", "48000", raw])
    if r.returncode:
        sys.exit("audio mix failed: " + r.stderr[-400:])
    meas = run(["ffmpeg", "-v", "info", "-i", raw, "-af", f"loudnorm={LOUDNESS}:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(meas[meas.rfind("{"):meas.rfind("}") + 1])
    ln = (f"loudnorm={LOUDNESS}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    final = os.path.join(out_dir, f"{part}_나레이션_v{version}.mp4")
    r = run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", raw, "-filter_complex", f"[1:a]{ln},aresample=48000[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
             "-movflags", "+faststart", final])
    if r.returncode:
        sys.exit("mux failed: " + r.stderr[-400:])

    # subtitles
    cues = []
    for p in plan:
        text = p["meta"]["text"]
        st, en, exact = char_times(p["meta"], text)
        pos, spans = 0, []
        for piece in split_cues(text):
            a = text.find(piece, pos)
            b = a + len(piece) - 1
            pos = b + 1
            spans.append((a, b))
        while spans:                                # R2: also split pieces longer than 5 s at a space
            a, b = spans.pop(0)
            if en[b] - st[a] > SUB_MAX_SEC and " " in text[a:b]:
                mid = (st[a] + en[b]) / 2
                cut = min((i for i in range(a + 1, b) if text[i] == " "), key=lambda i: abs(st[i] - mid))
                spans[:0] = [(a, cut - 1), (cut + 1, b)]
                continue
            cues.append([p["narr_start"] + st[a], p["narr_start"] + en[b], text[a:b + 1].strip(), p["id"], exact])
    for i in range(len(cues) - 1):                 # R4: no overlap
        cues[i][1] = min(cues[i][1], cues[i + 1][0] - 0.01)
    srt = os.path.join(out_dir, f"{part}_나레이션_v{version}.srt")
    with open(srt, "w") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(c[0])} --> {srt_time(c[1])}\n{c[2]}\n\n")

    json.dump({"part": part, "version": version, "video_in": video, "output": final, "srt": srt,
               "fps": FPS, "frames_in": n_frames, "frames_inserted": inserted, "expected_duration": total,
               "voice": VOICE_ID, "model": MODEL_ID, "seed": SEED, "lead": LEAD, "tail": TAIL,
               "loudness_target": LOUDNESS, "loudness_measured_in": m,
               "scenes": [{k: v for k, v in p.items() if k not in ("meta",)} | {"text": p["meta"]["text"]} for p in plan],
               "cues": [{"start": round(c[0], 3), "end": round(c[1], 3), "text": c[2], "scene": c[3], "aligned": c[4]}
                        for c in cues]},
              open(os.path.join(out_dir, f"plan_v{version}.json"), "w"), ensure_ascii=False, indent=1)
    os.remove(silent)
    print(f"built {final} frames {n_frames}+{inserted} = {total:.2f}s, cues {len(cues)}")


# ---------- verify (R8-R13, R2, R4, R5) ----------
def norm(s):
    s = s.lower()
    for k, v in SPELLING.items():
        s = s.replace(k.lower(), v.lower())
    return re.sub(r"[^0-9a-z가-힣]", "", s)


def cmd_verify(out_dir, version):
    plan = json.load(open(os.path.join(out_dir, f"plan_v{version}.json")))
    out = plan["output"]
    rows, ok = [], True

    dec = run(["ffmpeg", "-v", "error", "-i", out, "-f", "null", "-"]).stderr.strip()
    n_err = len(dec.splitlines()) if dec else 0
    rows.append(("R8 전체 디코딩", n_err == 0, f"오류 {n_err}건"))

    regress = {}
    for st in ("v:0", "a:0"):
        d = run(["ffprobe", "-v", "error", "-select_streams", st, "-show_entries", "packet=dts_time",
                 "-of", "csv=p=0", out]).stdout.split()
        vals = [float(x.strip(",")) for x in d if x.strip(",") not in ("N/A", "")]
        regress[st] = sum(1 for a, b in zip(vals, vals[1:]) if b < a)
    rows.append(("R9 타임스탬프 역행", not any(regress.values()), f"영상 {regress['v:0']}건 / 음성 {regress['a:0']}건"))

    vdur = duration(out, "v:0")
    diff = abs(vdur - plan["expected_duration"])
    rows.append(("R10 길이 오차", diff <= 4 / plan["fps"], f"예상 {plan['expected_duration']:.3f}s, 실제 {vdur:.3f}s, 오차 {diff:.3f}s"))

    lm = run(["ffmpeg", "-v", "info", "-i", out, "-vn", "-af", f"loudnorm={LOUDNESS}:print_format=json",
              "-f", "null", "-"]).stderr
    lm = json.loads(lm[lm.rfind("{"):lm.rfind("}") + 1])
    li, ltp = float(lm["input_i"]), float(lm["input_tp"])
    rows.append(("R7 음량", abs(li + 14) <= 1.0 and ltp <= -1.0, f"{li} LUFS (목표 -14 ±1), 최고 {ltp} dBTP (-1.0 이하)"))

    wav = os.path.join(out_dir, f"_verify16k_v{version}.wav")
    run(["ffmpeg", "-y", "-v", "error", "-i", out, "-vn", "-ac", "1", "-ar", "16000", wav])
    base = os.path.join(out_dir, f"_whisper_v{version}")
    run(["whisper-cli", "-m", WHISPER_MODEL, "-l", "ko", "-f", wav, "-oj", "-of", base], timeout=900)
    segs = json.load(open(base + ".json")).get("transcription", [])
    scene_rows = []
    for i, s in enumerate(plan["scenes"]):
        a = s["narr_start"]
        b = plan["scenes"][i + 1]["narr_start"] if i + 1 < len(plan["scenes"]) else plan["expected_duration"]
        heard = "".join(g["text"] for g in segs
                        if a - 0.5 <= (g["offsets"]["from"] + g["offsets"]["to"]) / 2000 < b)
        score = difflib.SequenceMatcher(None, norm(s["text"]), norm(heard)).ratio()
        scene_rows.append((s["id"], round(score, 3), heard.strip()))
    low = [r for r in scene_rows if r[1] < 0.8]
    rows.append(("R11 재전사 대조", not low, f"장면 {len(scene_rows)}개, 일치율 0.8 미만 {len(low)}개"))

    sheet_dir = os.path.join(out_dir, f"컨택트시트_v{version}")
    os.makedirs(sheet_dir, exist_ok=True)
    for s in plan["scenes"]:
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s['narr_start']:.3f}", "-i", out, "-frames:v", "1",
             "-vf", "scale=960:-2", "-q:v", "3", os.path.join(sheet_dir, f"{s['id']}_{s['narr_start']:07.2f}s.jpg")])
    rows.append(("R12 컨택트시트", True, f"{len(plan['scenes'])}장 (사람 확인)"))

    # reference only: screen still changing right after the narration starts (01 test finding)
    def thumb(t):
        b = run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", out, "-frames:v", "1", "-vf", "scale=160:90,format=gray",
                 "-f", "rawvideo", "-"], text=False).stdout
        return b
    late = []
    for s in plan["scenes"]:
        a, b = thumb(s["narr_start"]), thumb(s["narr_start"] + 2.5)
        if len(a) == len(b) == 160 * 90:
            # share of pixels that changed clearly; 5% separated the 3 mismatches seen by eye in the 01 test
            changed = sum(1 for x, y in zip(a, b) if abs(x - y) > 24) / len(a)
            if changed >= 0.05:
                late.append(f"{s['id']}({changed * 100:.0f}%)")
    rows.append(("참고: 말 시작 후 2.5초 안 화면 전환", True, f"{len(late)}곳 {' '.join(late)}"))

    cues = plan["cues"]
    long_lines = [c for c in cues if len(c["text"]) > SUB_MAX_CHARS]
    long_time = [c for c in cues if c["end"] - c["start"] > SUB_MAX_SEC]
    overlaps = sum(1 for a, b in zip(cues, cues[1:]) if b["start"] < a["end"])
    unaligned = sum(1 for c in cues if not c["aligned"])
    rows.append(("R2 자막 길이", not long_lines and not long_time,
                 f"36자 초과 {len(long_lines)}개, 5초 초과 {len(long_time)}개"))
    rows.append(("R4 자막 겹침", overlaps == 0, f"{overlaps}건"))
    # quoted text ('...') is what the instructor actually typed, so it may keep the Korean spelling
    spell = [k for s in plan["scenes"] for k in SPELLING if k in re.sub(r"'[^']*'", "", s["text"])]
    rows.append(("R5 표기", not spell, f"한글 표기 {len(spell)}건 {sorted(set(spell))}"))
    rows.append(("R1 글자 시각", unaligned == 0, f"정렬 실패 자막 {unaligned}개"))

    ok = all(r[1] for r in rows)
    lines = [f"# {plan['part']} 나레이션 검증 리포트 v{version}", "",
             f"- 대상: `{os.path.basename(out)}`", f"- 결과: {'**전체 통과**' if ok else '**실패 항목 있음**'}",
             f"- 음성: {plan['model']} / voice {plan['voice']} / seed {plan['seed']}",
             f"- 길이: 편집본 {plan['frames_in'] / plan['fps']:.2f}s + 정지 {plan['frames_inserted'] / plan['fps']:.2f}s",
             "", "| 검사 | 결과 | 상세 |", "|---|---|---|"]
    lines += [f"| {n} | {'통과' if p else '실패'} | {d} |" for n, p, d in rows]
    lines += ["", "## 장면별", "", "| 장면 | 정지 | 재전사 일치율 | 들린 문장 |", "|---|---|---|---|"]
    for (sid, score, heard), s in zip(scene_rows, plan["scenes"]):
        lines.append(f"| {sid} | {s['freeze_frames'] / plan['fps']:.1f}s | {score} | {heard[:80]} |")
    open(os.path.join(out_dir, f"검증리포트_v{version}.md"), "w").write("\n".join(lines) + "\n")
    for f in (wav,):
        os.remove(f)
    print("\n".join(f"{n}: {'PASS' if p else 'FAIL'} {d}" for n, p, d in rows))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    {"tts": cmd_tts, "build": cmd_build, "verify": cmd_verify}[cmd](*args)
