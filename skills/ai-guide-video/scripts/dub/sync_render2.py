"""Narrated render v4: continuous voice, video retimed to the voice, mouse-arrival sync, few zooms.

Usage: sync_render2.py <scenes.jsonl> <edited_video.mp4> <cache_dir> <focus.py> <cursor_track.json> <out_dir> <version>

User feedback 2 (2026-11-27) on v3: the voice kept breaking, mouse motion and script were out of sync,
and zoom was overused. This version:
- Voice: each scene clip is cut only between sentences (at the middle of the natural pause). A pause is
  inserted only between sentences and only when the video cannot catch up at SMAX speed.
- Video: piecewise time remap. Each sync point (focus.SYNC) shows its screen moment at the planned
  speech time. Slack is absorbed by holding the frame where the mouse is still before it moves to the
  target (or just before a click). Excess video is played faster (up to SMAX between sentences,
  SMAX_IN inside one sentence).
- Mouse sync: "mouse" sync points use the cursor track (960x540, 10 fps) - the first stay of 0.3 s or more
  inside the target box within the scene, after the previous sync point.
- Show the entire window by default. Only explicitly selected legacy modes use zooms.
- A mark ends early when the screen under its box changes (2026-11-29: boxes stayed on the next screen after clicks).
Writes <part>_나레이션_v<version>.mp4/.srt and plan_v<version>.json for `narrate.py verify`.
"""
import importlib.util, json, math, os, re, subprocess, sys
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import narrate as NR      # noqa: E402
import sync_render as SR  # noqa: E402
import follow_camera as FC

FPS, W, H = SR.FPS, SR.W, SR.H
SCENE_GAP, FIRST_LEAD, SCENE_LEAD = 0.35, 0.3, 0.3
SMAX, SMAX_IN = 2.0, 3.0
DWELL_MIN, BOX_MARGIN = 0.3, 8
ZOOM_LEAD, ZOOM_TAIL = 0.6, 0.8
# Marks (user feedback 4, 2026-11-28: "네모칸이 사라져야 하는 타이밍에 늦게 사라지고 있어"): end 0.3 s after the phrase,
# show at least 0.7 s. sync_render.py keeps the old 1.0 s / 1.8 s for the rejected v3 method only.
MARK_TAIL, MARK_MIN = 0.3, 0.7


def load(path):
    spec = importlib.util.spec_from_file_location("focus", path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def c960(box, m=BOX_MARGIN):
    x0, y0, x1, y1 = SR.to_canvas(box)
    return (x0 / 4 - m, y0 / 4 - m, x1 / 4 + m, y1 / 4 + m)


class Cursor:
    def __init__(self, path):
        self.tr = [o for o in json.load(open(path))]
        self.ok = [o for o in self.tr if o[3] < 3000]

    def dwell_start(self, box, lo, hi):
        X0, Y0, X1, Y1 = c960(box)
        run = None
        for o in self.ok:
            if o[0] < lo or o[0] > hi:
                continue
            inside = X0 <= o[1] <= X1 and Y0 <= o[2] <= Y1
            if inside:
                if run is None:
                    run = [o[0], o[0]]
                elif o[0] - run[1] <= 0.15:
                    run[1] = o[0]
                else:
                    run = [o[0], o[0]]
                if run[1] - run[0] >= DWELL_MIN:
                    return run[0]
            else:
                run = None
        return None

    def move_start(self, t_arrive, floor):
        """Last time before t_arrive when the cursor was still (start of the move to the target)."""
        pts = [o for o in self.ok if floor <= o[0] <= t_arrive]
        for a, b in zip(reversed(pts[:-1]), reversed(pts[1:])):
            if abs(a[1] - b[1]) + abs(a[2] - b[2]) <= 2 and t_arrive - a[0] > 0.15:
                return a[0]
        return max(floor, t_arrive - 1.0)


def sentence_units(scenes, cache_dir):
    units = []
    for s in scenes:
        text = s["narration"]; k = NR.cache_key(text)
        mp3 = os.path.join(cache_dir, k + ".mp3"); meta = json.load(open(os.path.join(cache_dir, k + ".json")))
        st, en, exact = NR.char_times(meta, text); clip = NR.duration(mp3)
        cuts = [0] + [m.end() for m in re.finditer(r"[.?!]\s+", text)]
        for i, c in enumerate(cuts):
            nxt = cuts[i + 1] if i + 1 < len(cuts) else len(text)
            cs = 0.0 if i == 0 else (en[SR.last_nonspace(text, c - 1)] + st[c]) / 2
            ce = clip if i + 1 == len(cuts) else (en[SR.last_nonspace(text, nxt - 1)] + st[nxt]) / 2
            units.append({"scene": s["id"], "mp3": mp3, "c0": c, "c1": nxt, "cs": cs, "ce": ce, "st": st, "en": en,
                          "exact": exact, "text": text, "scene_first": i == 0, "pause": 0.0})
    return units


def layout(units):
    """Place units back to back (scene gap between scenes) plus any inserted pauses."""
    t, prev = FIRST_LEAD, None
    for u in units:
        if prev is not None:
            t += SCENE_GAP if u["scene"] != prev else 0.0
        t += u["pause"]
        u["T"] = t; u["end"] = t + (u["ce"] - u["cs"])
        t, prev = u["end"], u["scene"]


def speech_time(units, sid, char):
    for u in units:
        if u["scene"] == sid and u["c0"] <= char < u["c1"]:
            return u["T"] + u["st"][char] - u["cs"], u
    raise KeyError((sid, char))


def speech_end(units, sid, char):
    for u in units:
        if u["scene"] == sid and u["c0"] <= char < u["c1"]:
            return u["T"] + u["en"][char] - u["cs"]
    raise KeyError((sid, char))


def build_sync(scenes, units, focus, cur, log):
    """Resolve sync points to (scene, char, input time, offset, kind, hold_at hint)."""
    byid = {s["id"]: s for s in scenes}
    pts, last_e = [], 0.0
    for s in scenes:                                   # scene starts: voice begins SCENE_LEAD after the cut
        pts.append({"scene": s["id"], "char": 0, "e": s["start"], "off": SCENE_LEAD, "kind": "scene", "hold": None})
    for sid, phrase, kind, target, off in focus.SYNC:
        s = byid.get(sid)
        if not s:
            continue
        p = s["narration"].find(phrase)
        if p < 0:
            sys.exit(f"sync phrase not found: {sid} {phrase}")
        if kind == "mouse":
            prev = max([q["e"] for q in pts if q["scene"] == sid] + [s["start"]])
            e = cur.dwell_start(target, max(prev, s["start"] - 0.5), s["end"] + 5.0)
            if e is None:
                log.append(f"mouse not found: {sid} {phrase}")
                continue
            hold = cur.move_start(e, max(prev, s["start"]))
        else:
            e, hold = float(target), float(target) - 0.25
        pts.append({"scene": sid, "char": p, "e": e, "off": off, "kind": kind, "hold": hold, "phrase": phrase})
    first_end = {}                                     # a scene-start point yields to any sync in the first sentence
    for u in units:
        if u["scene_first"]:
            first_end[u["scene"]] = u["c1"]
    explicit = {(q["scene"]) for q in pts if q["kind"] != "scene" and q["char"] < first_end[q["scene"]]}
    pts = [q for q in pts if not (q["kind"] == "scene" and q["scene"] in explicit)]
    order = {s["id"]: i for i, s in enumerate(scenes)}
    pts.sort(key=lambda q: (order[q["scene"]], q["char"]))
    clean = []
    for q in pts:                                      # events must move forward with the script
        if clean and q["e"] <= clean[-1]["e"] + 0.02:
            log.append(f"dropped (out of order): {q['scene']} {q.get('phrase', 'scene start')} e={q['e']:.2f}")
            continue
        clean.append(q)
    return clean


def plan(units, pts, n_frames, log):
    layout(units)
    ctrl = [(0.0, 0.0, None)]                          # (input t, output t, hold_at)
    ctrl_units = []                                    # sentence unit of each sync point after the first
    for q in pts:
        for _ in range(8):
            sp, u = speech_time(units, q["scene"], q["char"])
            t = sp - q["off"]
            e0, t0, _ = ctrl[-1]
            de, dt = q["e"] - e0, t - t0
            if dt >= de - 1e-6:
                break
            prev_unit = ctrl_units[-1] if ctrl_units else None
            same_sentence = prev_unit is u
            limit = SMAX_IN if same_sentence else SMAX
            if dt > 0 and de / dt <= limit:
                break
            if same_sentence:
                if dt <= 0 or de / dt > SMAX_IN:
                    log.append(f"speed cap inside sentence: {q['scene']} {q.get('phrase', '')} need {de / max(dt, 1e-3):.1f}x")
                break
            u["pause"] += de / SMAX - dt + 0.01
            layout(units)
        sp, u = speech_time(units, q["scene"], q["char"])
        t = max(sp - q["off"], ctrl[-1][1] + 1.0 / FPS)
        ctrl.append((q["e"], t, q["hold"]))
        ctrl_units.append(u)
    total_audio = units[-1]["end"] + 0.6
    e_end = n_frames / FPS
    t_end = max(total_audio, ctrl[-1][1] + (e_end - ctrl[-1][0]))
    ctrl.append((e_end, t_end, None))
    return ctrl, t_end


def frame_map(ctrl, total):
    """Output frame -> input time. Stretch: play 1x, holding at hold_at. Compress: uniform speed-up."""
    n = int(round(total * FPS)); out = np.zeros(n)
    segs = []
    for (e0, t0, _), (e1, t1, hold) in zip(ctrl, ctrl[1:]):
        segs.append((e0, t0, e1, t1, hold))
    j = 0
    for k in range(n):
        t = k / FPS
        while j + 1 < len(segs) and t >= segs[j][3]:
            j += 1
        e0, t0, e1, t1, hold = segs[j]
        de, dt = e1 - e0, t1 - t0
        if dt <= 1e-9:
            x = e1
        elif dt >= de:
            h = min(max(hold if hold is not None else e1 - 1.0 / FPS, e0), e1)
            extra = dt - de
            r = t - t0
            x = e0 + r if r < h - e0 else (h if r < h - e0 + extra else e0 + r - extra)
        else:
            x = e0 + (t - t0) * de / dt
        out[k] = x
    return out


def plan_zooms(units, focus, scenes, fmap=None, track=None, marks=()):
    mode = getattr(focus, "CAMERA_MODE", "off")
    if mode not in ("guided", "follow", "fixed", "off"):
        raise ValueError("CAMERA_MODE: guided, follow, fixed, off")
    windows = []
    ids = {s["id"] for s in scenes}
    full = (0.0, 0.0, float(W)); keys = [[0.0, full]]
    if mode == "off":
        return [(0., full, full)]
    for sid, p0, p1, box, z in focus.ZOOMS:
        if sid not in ids:
            continue
        text = next(u["text"] for u in units if u["scene"] == sid)
        if mode == "guided":
            if not p0 or not p1 or text.count(p0)!=1 or text.count(p1)!=1 or text.index(p1)<text.index(p0):
                raise ValueError(f"확대 구절을 다시 지정하세요. {sid} {p0} / {p1}")
            windows.append((speech_time(units,sid,text.index(p0))[0],
                            speech_end(units,sid,SR.last_nonspace(text,text.index(p1)+len(p1)-1)),
                            SR.to_canvas(box),z,sid))
            continue
        a = text.find(p0)
        b = text.find(p1, max(a, 0)) if mode == "follow" else text.find(p1)
        if a < 0 or b < 0:
            sys.exit(f"zoom phrase not found: {sid} {p0} / {p1}")
        t0 = speech_time(units, sid, a)[0] - ZOOM_LEAD
        t1 = speech_end(units, sid, SR.last_nonspace(text, b + len(p1) - 1)) + ZOOM_TAIL
        if mode == "follow":
            windows.append((t0 + ZOOM_LEAD, t1 - ZOOM_TAIL, SR.to_canvas(box), z))
            continue
        keys.append([max(keys[-1][0] + 0.05, t0), SR.view_rect(SR.to_canvas(box), z)])
        keys.append([t1, full])
    if mode == "guided":
        import guided_camera
        moves = [(s,p) for s,p in getattr(focus,"REFRAMES",[]) if s in ids]
        if windows or moves:
            if fmap is None:
                raise ValueError("guided requires a frame map")
            return guided_camera.plan(fmap, [] if track is None else track, windows, marks,
                                      moves, (W,H), FPS, SR.view_rect)
    if windows:
        if fmap is None or track is None:
            raise ValueError("follow requires a frame map and a cursor track")
        return FC.plan(fmap, track, windows, marks, W, H, FPS)
    cam = [(keys[0][0], full, full)]
    for k in range(1, len(keys)):
        cam.append((keys[k][0], SR.view_at(cam, keys[k][0]), keys[k][1]))
    return cam


def plan_marks(units, focus, scenes):
    ids = {s["id"] for s in scenes}; marks = []
    for sid, phrase, box, shape in focus.MARKS:
        if sid not in ids:
            continue
        text = next(u["text"] for u in units if u["scene"] == sid)
        p = text.find(phrase)
        if p < 0:
            sys.exit(f"mark phrase not found: {sid} {phrase}")
        t0 = speech_time(units, sid, p)[0]
        t1 = speech_end(units, sid, SR.last_nonspace(text, p + len(phrase) - 1))
        marks.append({"scene": sid, "phrase": phrase, "box": SR.to_canvas(box), "shape": shape, "z": 1.0,
                      "t0": t0, "t1": max(t1 + MARK_TAIL, t0 + MARK_MIN)})
    marks.sort(key=lambda m: m["t0"])
    for a, b in zip(marks, marks[1:]):
        a["t1"] = min(a["t1"], b["t0"] - 0.05)
    return marks


GONE_DIFF, GONE_FRAC = 40, 0.4   # changed: 40% of the area moved by more than 40 gray levels ...
GONE_CORR, GONE_MIN = 0.6, 0.5   # ... and the pattern no longer matches (selection highlight keeps it); shown >= 0.5 s


def mark_gone(m, frame, t):
    """End a mark when the screen under it changes (click opened another screen, text scrolled).
    Compares the source frame inside the mark box with the frame at the mark start. A cursor passing
    over the box changes well under 40% of it."""
    if m.get("gone_at") is not None:
        return True
    x0, y0, x1, y1 = (int(round(v)) for v in m["box"])
    x0, y0 = max(0, x0 - 6), max(0, y0 - 6)
    x1, y1 = min(W, x1 + 6), min(H, y1 + 6)
    crop = cv2.cvtColor(np.ascontiguousarray(frame[y0:y1:2, x0:x1:2]), cv2.COLOR_BGR2GRAY).astype(np.int16)
    if "ref" not in m:
        m["ref"] = crop
        return False
    if t - m["t0"] < GONE_MIN:
        return False
    ref = m["ref"]
    if crop.shape != ref.shape:
        m["gone_at"] = round(t, 3)
        return True
    if (np.abs(crop - ref) > GONE_DIFF).mean() <= GONE_FRAC:
        return False
    a, b = ref.astype(np.float32).ravel(), crop.astype(np.float32).ravel()
    sa, sb = a.std(), b.std()
    corr = float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb)) if sa > 8 and sb > 8 else 0.0
    if abs(corr) >= GONE_CORR:     # same text, new colors (selected, pressed, hovered)
        return False
    m["gone_at"] = round(t, 3)
    return True


def render_video(video, fmap, marks, cam, silent):
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "h264_videotoolbox", "-q:v", "65", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", silent], stdin=subprocess.PIPE)
    size = W * H * 3; idx = -1; frame = None; cidx = 0
    for k, x in enumerate(fmap):
        want = int(round(x * FPS))
        while idx < want:
            buf = dec.stdout.read(size)
            if len(buf) < size:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3); idx += 1
        t = k / FPS
        cidx, x0, y0, z = SR.camera(cam, t, cidx)
        act = [m for m in marks if m["t0"] <= t <= m["t1"] and not mark_gone(m, frame, t)]
        if isinstance(cam, dict) and z > 1.000000001:
            img = FC.apply(frame, SR.view_at(cam, t))
        elif z > 1.001:
            img = cv2.warpAffine(frame, np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]]), (W, H), flags=cv2.INTER_LINEAR)
        elif act:
            img = frame.copy()
        else:
            img = frame
        for m in act:
            SR.draw_mark(img, m, t, x0, y0, z)
        enc.stdin.write(img.tobytes())
    dec.stdout.close(); dec.terminate()
    enc.stdin.close(); enc.wait(); dec.wait()


def main(scenes_path, video, cache_dir, focus_path, track_path, out_dir, version):
    os.makedirs(out_dir, exist_ok=True)
    scenes = [json.loads(l) for l in open(scenes_path) if l.strip()]
    part = scenes[0]["id"].split("-")[0]
    focus, cur = load(focus_path), Cursor(track_path)
    n_frames = int(NR.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                           "stream=nb_read_packets", "-of", "csv=p=0", video]).stdout.strip())
    log = []
    units = sentence_units(scenes, cache_dir)
    layout(units)
    pts = build_sync(scenes, units, focus, cur, log)
    ctrl, total = plan(units, pts, n_frames, log)
    fmap = frame_map(ctrl, total)
    marks = plan_marks(units, focus, scenes)
    cam = plan_zooms(units, focus, scenes, fmap, cur.tr, marks)
    if isinstance(cam, dict):
        log.extend(cam.get("notes", []))
    if isinstance(cam, dict) and cam["untracked_windows"]:
        log.append(f"커서 미검출 확대 구간 {cam['untracked_windows']}곳 · 지정 상자 확인 필요")
    pauses = [(u["scene"], round(u["pause"], 2)) for u in units if u["pause"] > 0.05]
    holds = sum(1 for a, b in zip(fmap, fmap[1:]) if b == a) / FPS
    print(f"units {len(units)}, sync {len(pts)}, total {total:.2f}s, held {holds:.1f}s, pauses {pauses}", flush=True)
    for line in log:
        print("  note:", line)

    silent = os.path.join(out_dir, f"_video_v{version}.mp4")
    render_video(video, fmap, marks, cam, silent)
    for m in marks:
        m.pop("ref", None)
    gone = [m for m in marks if m.get("gone_at") is not None]
    print(f"marks ended early (screen changed under the box): {len(gone)}/{len(marks)}", flush=True)
    for m in gone:
        print(f"  mark end: {m['scene']} {m['phrase']} {m['t0']:.2f}->{m['gone_at']:.2f} (planned {m['t1']:.2f})")
    raw = os.path.join(out_dir, f"_narration_raw_v{version}.wav")
    SR.render_audio(units, total, raw)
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

    cues = SR.build_cues(units)
    srt = os.path.join(out_dir, f"{part}_나레이션_v{version}.srt")
    with open(srt, "w") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{NR.srt_time(c[0])} --> {NR.srt_time(c[1])}\n{c[2]}\n\n")
    n_out = len(fmap)
    json.dump({"part": part, "version": version, "method": "sync_render2 (continuous voice, retimed video)",
               "video_in": video, "output": final, "srt": srt, "fps": FPS, "frames_in": n_frames,
               "frames_inserted": n_out - n_frames, "expected_duration": n_out / FPS,
               "voice": NR.VOICE_ID, "model": NR.MODEL_ID, "seed": NR.SEED, "loudness_measured_in": m,
               "scenes": [{"id": s["id"], "narr_start": next(u for u in units if u["scene"] == s["id"])["T"]
                           + next(u for u in units if u["scene"] == s["id"])["st"][0], "text": s["narration"],
                           "freeze_frames": 0} for s in scenes],
               "units": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in u.items()
                          if k in ("scene", "c0", "c1", "cs", "ce", "T", "end", "pause")} for u in units],
               "sync": pts, "control": ctrl, "notes": log, "held_seconds": holds,
               "marks": marks, "camera": cam,
               "cues": [{"start": round(c[0], 3), "end": round(c[1], 3), "text": c[2], "scene": c[3], "aligned": c[4]}
                        for c in cues]},
              open(os.path.join(out_dir, f"plan_v{version}.json"), "w"), ensure_ascii=False, indent=1)
    print(f"built {final} {n_out / FPS:.2f}s, cues {len(cues)}")


if __name__ == "__main__":
    main(*sys.argv[1:8])
