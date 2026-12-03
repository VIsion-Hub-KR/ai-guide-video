"""Narrated render with phrase-level screen sync, zoom and highlight marks (03 guide, v2 method).

Usage: sync_render.py <scenes.jsonl> <edited_video.mp4> <cache_dir> <focus.py> <out_dir> <version>

- Narration audio comes from the narrate.py cache (same voice/model/seed). Each scene clip is cut into
  chunks at sentence ends and at anchor phrases (focus.ANCHORS). An anchored chunk starts so that its first
  character is spoken at (output time of the screen event + offset). If the screen would run ahead, the frame
  just before the event is held (freeze). If the voice would run ahead, the chunk waits (silence).
- Zoom and marks (focus.FOCUS) follow the spoken phrase times. Coordinates use the 1000-wide capture grid,
  mapped to the 3840x2160 edit canvas by X = 3.165x + 336, Y = 3.165y + 56.
- Writes <part>_나레이션_v<version>.mp4/.srt and plan_v<version>.json compatible with `narrate.py verify`.
Requires opencv (run with the scratch venv python).
"""
import importlib.util, json, math, os, re, subprocess, sys
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import narrate as NR  # noqa: E402

FPS, W, H = 30, 3840, 2160
# 1000-wide capture grid -> edit canvas. Default: 03 (4096x2648 source in 3342x2160, x pad 249).
# Windows VM recordings (4096x2460 crop, 3596x2160, x pad 122): SR_MAP=3.596,122,3.596,0 SR_CONTENT_X=122,3718
MAP = tuple(float(v) for v in os.environ.get("SR_MAP", "3.165,336,3.165,56").split(","))
GAP_SCENE, LEAD = 0.25, 0.3
ZOOM_DUR, PRE_ZOOM, HOLD_MIN, TAIL_MARK, JOIN_GAP = 0.8, 0.6, 1.8, 1.0, 1.4   # zoom in/out: ease-in-out cubic
CONTENT_X = tuple(float(v) for v in os.environ.get("SR_CONTENT_X", "249,3591").split(","))   # content span (dark side pads)
RED, WHITE = (48, 59, 255), (255, 255, 255)


def load_focus(path):
    spec = importlib.util.spec_from_file_location("focus", path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m.ANCHORS, m.FOCUS


def to_canvas(b):
    x0, y0, x1, y1 = b
    return (MAP[0] * x0 + MAP[1], MAP[2] * y0 + MAP[3], MAP[0] * x1 + MAP[1], MAP[2] * y1 + MAP[3])


def last_nonspace(text, i):
    while i > 0 and text[i] == " ":
        i -= 1
    return i


def build_chunks(scenes, cache_dir, anchors):
    chunks = []
    for s in scenes:
        text = s["narration"]; k = NR.cache_key(text)
        mp3 = os.path.join(cache_dir, k + ".mp3"); meta = json.load(open(os.path.join(cache_dir, k + ".json")))
        st, en, exact = NR.char_times(meta, text); clip = NR.duration(mp3)
        splits = {0}
        for m in re.finditer(r"[.?!]\s+", text):
            splits.add(m.end())
        amap = {}
        for sid, phrase, ev, off in anchors:
            if sid != s["id"]:
                continue
            p = text.find(phrase)
            if p < 0:
                sys.exit(f"anchor phrase not found: {sid} {phrase}")
            splits.add(p); amap[p] = (ev, off)
        sp = sorted(splits)
        for i, c in enumerate(sp):
            nxt = sp[i + 1] if i + 1 < len(sp) else len(text)
            cs = 0.0 if i == 0 else (en[last_nonspace(text, c - 1)] + st[c]) / 2
            ce = clip if i + 1 == len(sp) else (en[last_nonspace(text, nxt - 1)] + st[nxt]) / 2
            anchor = amap.get(c)
            if anchor is None and i == 0:
                anchor = (s["start"], LEAD)
            chunks.append({"scene": s["id"], "mp3": mp3, "c0": c, "c1": nxt, "cs": cs, "ce": ce,
                           "first_rel": st[c] - cs, "anchor": anchor, "st": st, "en": en, "exact": exact,
                           "text": text, "scene_first": i == 0})
    return chunks


def plan_timeline(chunks, n_frames):
    freezes = {}  # input frame index -> extra copies

    def out_t(e):
        f = int(round(e * FPS))
        return e + sum(n for k, n in freezes.items() if k < f) / FPS

    prev_end, prev_scene, last_ev = 0.0, None, 0.0
    for ch in chunks:
        earliest = prev_end + (GAP_SCENE if prev_scene and ch["scene"] != prev_scene else 0.0)
        if ch["anchor"]:
            ev, off = ch["anchor"]
            ev = max(ev, last_ev)                      # events must stay in order
            desired = out_t(ev) + off - ch["first_rel"]
            if desired < earliest - 1e-3:
                f = max(0, int(round(ev * FPS)) - 1)
                freezes[f] = freezes.get(f, 0) + int(math.ceil((earliest - desired) * FPS))
                desired = out_t(ev) + off - ch["first_rel"]
            ch["T"] = max(earliest, desired); last_ev = ev
        else:
            ch["T"] = earliest
        ch["end"] = ch["T"] + (ch["ce"] - ch["cs"])
        prev_end, prev_scene = ch["end"], ch["scene"]
    video_end = out_t(n_frames / FPS)
    total = max(prev_end + 0.6, video_end)
    if total > video_end + 1e-3:
        freezes[n_frames - 1] = freezes.get(n_frames - 1, 0) + int(math.ceil((total - video_end) * FPS))
    total_frames = n_frames + sum(freezes.values())
    return freezes, total_frames / FPS, total_frames


def phrase_time(chunks, sid, char):
    for ch in chunks:
        if ch["scene"] == sid and ch["c0"] <= char < ch["c1"]:
            return ch["T"] + ch["st"][char] - ch["cs"], ch["T"] + ch["en"][char] - ch["cs"]
    return None


def plan_focus(chunks, focus):
    marks = []
    for sid, phrase, box, shape, z in focus:
        ch0 = next(c for c in chunks if c["scene"] == sid)
        p = ch0["text"].find(phrase)
        if p < 0:
            sys.exit(f"focus phrase not found: {sid} {phrase}")
        t0 = phrase_time(chunks, sid, p)[0]
        t_end = phrase_time(chunks, sid, last_nonspace(ch0["text"], p + len(phrase) - 1))[1]
        marks.append({"scene": sid, "phrase": phrase, "box": to_canvas(box), "shape": shape, "z": z,
                      "t0": t0, "t1": max(t_end + TAIL_MARK, t0 + HOLD_MIN)})
    marks.sort(key=lambda m: m["t0"])
    for a, b in zip(marks, marks[1:]):
        a["t1"] = min(a["t1"], b["t0"] - 0.05)
    # camera keys: [start, target view rect (x0, y0, w)]; each move eases from the view at its start time
    full = (0.0, 0.0, float(W))
    keys = [[0.0, full]]
    zs = [m for m in marks if m["z"] > 1.0]
    for i, m in enumerate(zs):
        keys.append([max(keys[-1][0] + 0.05, m["t0"] - PRE_ZOOM), view_rect(m["box"], m["z"])])
        nxt = zs[i + 1]["t0"] - PRE_ZOOM if i + 1 < len(zs) else 1e9
        if nxt - m["t1"] > JOIN_GAP:
            keys.append([m["t1"], full])
    cam = [(keys[0][0], full, full)]
    for k in range(1, len(keys)):
        start = keys[k][0]
        cam.append((start, view_at(cam, start), keys[k][1]))   # (start, from_rect, to_rect)
    return marks, cam


def view_rect(box, z):
    x0, y0, x1, y1 = box
    w, h = W / z, H / z
    lo, hi = CONTENT_X if w <= CONTENT_X[1] - CONTENT_X[0] else (0.0, float(W))
    vx = min(max((x0 + x1) / 2 - w / 2, lo), hi - w)
    vy = min(max((y0 + y1) / 2 - h / 2, 0.0), H - h)
    return (vx, vy, w)


def ease_in_out(p):
    """Cubic ease-in-out: slow start, fast middle, slow stop."""
    p = min(1.0, max(0.0, p))
    return 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


def view_at(cam, t):
    idx = max(i for i, c in enumerate(cam) if c[0] <= t)
    s, a, b = cam[idx]
    e = ease_in_out((t - s) / ZOOM_DUR)
    return tuple(a[j] + (b[j] - a[j]) * e for j in range(3))


def camera(cam, t, idx):
    while idx + 1 < len(cam) and cam[idx + 1][0] <= t:
        idx += 1
    s, a, b = cam[idx]
    e = ease_in_out((t - s) / ZOOM_DUR)
    x0, y0, w = (a[j] + (b[j] - a[j]) * e for j in range(3))
    return idx, x0, y0, W / w


def draw_mark(img, m, t, x0, y0, z):
    bx0, by0, bx1, by1 = [(v - (x0 if i % 2 == 0 else y0)) * z for i, v in enumerate(m["box"])]
    pop = 1.0 + 0.35 * (1 - ease_in_out((t - m["t0"]) / 0.3))
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    hw, hh = (bx1 - bx0) / 2 * pop + 14, (by1 - by0) / 2 * pop + 14
    th = 9
    if m["shape"] == "circle":
        r = int(max(hw, hh) * 1.15)
        c = (int(cx), int(cy))
        cv2.circle(img, c, r, WHITE, th + 8, cv2.LINE_AA); cv2.circle(img, c, r, RED, th, cv2.LINE_AA)
        dx, dy = (1, 1) if cx < W * 0.7 else (-1, 1)
        if cy > H * 0.7:
            dy = -1
        tip = (int(cx + dx * r * 0.78), int(cy + dy * r * 0.78))
        tail = (int(cx + dx * (r + 230)), int(cy + dy * (r + 170)))
        cv2.arrowedLine(img, tail, tip, WHITE, 22, cv2.LINE_AA, tipLength=0.32)
        cv2.arrowedLine(img, tail, tip, RED, 13, cv2.LINE_AA, tipLength=0.32)
    else:
        p0 = (int(cx - hw), int(cy - hh)); p1 = (int(cx + hw), int(cy + hh))
        cv2.rectangle(img, p0, p1, WHITE, th + 8, cv2.LINE_AA); cv2.rectangle(img, p0, p1, RED, th, cv2.LINE_AA)


def render_video(video, freezes, total_frames, marks, cam, silent):
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "h264_videotoolbox", "-q:v", "65", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", silent], stdin=subprocess.PIPE)
    size = W * H * 3; i = out = 0; cidx = 0
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        for _ in range(1 + freezes.get(i, 0)):
            t = out / FPS
            cidx, x0, y0, z = camera(cam, t, cidx)
            act = [m for m in marks if m["t0"] <= t <= m["t1"]]
            if z > 1.001:
                M = np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]])
                img = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR)
            elif act:
                img = frame.copy()
            else:
                img = frame
            for m in act:
                draw_mark(img, m, t, x0, y0, z)
            enc.stdin.write(img.tobytes()); out += 1
        i += 1
    enc.stdin.close(); enc.wait(); dec.wait()
    if out != total_frames:
        sys.exit(f"frame count mismatch: wrote {out}, planned {total_frames}")
    return i


def render_audio(chunks, total, raw):
    inputs, filt = [], []
    for i, ch in enumerate(chunks):
        inputs += ["-i", ch["mp3"]]
        filt.append(f"[{i}:a]atrim=start={ch['cs']:.3f}:end={ch['ce']:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                    f"adelay=delays={int(round(ch['T'] * 1000))}:all=1[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(chunks)))
    filt.append(f"{mix}amix=inputs={len(chunks)}:normalize=0:dropout_transition=0,apad=whole_dur={total:.3f},"
                f"atrim=0:{total:.3f}[mix]")
    script = raw + ".filter.txt"; open(script, "w").write(";\n".join(filt))
    r = NR.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex_script", script, "-map", "[mix]",
                "-ac", "1", "-ar", "48000", raw])
    os.remove(script)
    if r.returncode:
        sys.exit("audio mix failed: " + r.stderr[-400:])


def build_cues(chunks):
    cues = []
    for ch in chunks:
        text, st, en = ch["text"], ch["st"], ch["en"]
        piece_text = text[ch["c0"]:ch["c1"]]
        pos, spans = 0, []
        for piece in NR.split_cues(piece_text):
            a = piece_text.find(piece, pos); b = a + len(piece) - 1; pos = b + 1
            spans.append((ch["c0"] + a, ch["c0"] + b))
        base = ch["T"] - ch["cs"]
        while spans:
            a, b = spans.pop(0)
            if en[b] - st[a] > NR.SUB_MAX_SEC and " " in text[a:b]:
                mid = (st[a] + en[b]) / 2
                cut = min((i for i in range(a + 1, b) if text[i] == " "), key=lambda i: abs(st[i] - mid))
                spans[:0] = [(a, cut - 1), (cut + 1, b)]
                continue
            cues.append([base + st[a], base + en[b], text[a:b + 1].strip(), ch["scene"], ch["exact"]])
    for i in range(len(cues) - 1):
        cues[i][1] = min(cues[i][1], cues[i + 1][0] - 0.01)
    return cues


def main(scenes_path, video, cache_dir, focus_path, out_dir, version):
    os.makedirs(out_dir, exist_ok=True)
    scenes = [json.loads(l) for l in open(scenes_path) if l.strip()]
    part = scenes[0]["id"].split("-")[0]
    anchors, focus = load_focus(focus_path)
    n_frames = int(NR.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                           "stream=nb_read_packets", "-of", "csv=p=0", video]).stdout.strip())
    chunks = build_chunks(scenes, cache_dir, anchors)
    freezes, total, total_frames = plan_timeline(chunks, n_frames)
    marks, cam = plan_focus(chunks, focus)
    print(f"chunks {len(chunks)}, freezes {len(freezes)} ({sum(freezes.values()) / FPS:.1f}s), total {total:.2f}s, "
          f"marks {len(marks)}, camera keys {len(cam)}", flush=True)

    silent = os.path.join(out_dir, f"_video_v{version}.mp4")
    render_video(video, freezes, total_frames, marks, cam, silent)
    raw = os.path.join(out_dir, f"_narration_raw_v{version}.wav")
    render_audio(chunks, total, raw)
    meas = NR.run(["ffmpeg", "-v", "info", "-i", raw, "-af", f"loudnorm={NR.LOUDNESS}:print_format=json",
                   "-f", "null", "-"]).stderr
    m = json.loads(meas[meas.rfind("{"):meas.rfind("}") + 1])
    ln = (f"loudnorm={NR.LOUDNESS}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    final = os.path.join(out_dir, f"{part}_나레이션_v{version}.mp4")
    r = NR.run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", raw, "-filter_complex", f"[1:a]{ln},aresample=48000[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
                "-movflags", "+faststart", final])
    if r.returncode:
        sys.exit("mux failed: " + r.stderr[-400:])
    os.remove(silent)

    cues = build_cues(chunks)
    srt = os.path.join(out_dir, f"{part}_나레이션_v{version}.srt")
    with open(srt, "w") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{NR.srt_time(c[0])} --> {NR.srt_time(c[1])}\n{c[2]}\n\n")

    plan_scenes = []
    for s in scenes:
        first = next(c for c in chunks if c["scene"] == s["id"])
        lo, hi = int(round(s["start"] * FPS)), int(round(s["end"] * FPS))
        plan_scenes.append({"id": s["id"], "narr_start": first["T"] + first["first_rel"], "text": s["narration"],
                            "freeze_frames": sum(n for k, n in freezes.items() if lo <= k < hi)})
    json.dump({"part": part, "version": version, "method": "sync_render (phrase anchors + zoom marks)",
               "video_in": video, "output": final, "srt": srt, "fps": FPS, "frames_in": n_frames,
               "frames_inserted": total_frames - n_frames, "expected_duration": total,
               "voice": NR.VOICE_ID, "model": NR.MODEL_ID, "seed": NR.SEED, "loudness_measured_in": m,
               "scenes": plan_scenes,
               "chunks": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in c.items()
                           if k in ("scene", "c0", "c1", "cs", "ce", "T", "end", "anchor")} for c in chunks],
               "freezes": {str(k): v for k, v in sorted(freezes.items())},
               "marks": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in mk.items()} for mk in marks],
               "camera": cam,
               "cues": [{"start": round(c[0], 3), "end": round(c[1], 3), "text": c[2], "scene": c[3], "aligned": c[4]}
                        for c in cues]},
              open(os.path.join(out_dir, f"plan_v{version}.json"), "w"), ensure_ascii=False, indent=1)
    print(f"built {final} {total:.2f}s, cues {len(cues)}")


if __name__ == "__main__":
    main(*sys.argv[1:7])
