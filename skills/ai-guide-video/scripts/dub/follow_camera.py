"""Offline camera planning. Input times are edited seconds, windows are narration seconds.
Store the final viewport once so render and OCR use precisely the same transform.
"""
import math
import numpy as np
import cv2


def _smooth(values, radius):
    # Symmetric low pass: no causal lag at the click and no overshoot.
    weights = np.hanning(2 * radius + 3)[1:-1]
    return np.convolve(np.pad(values, radius, mode="edge"), weights / weights.sum(), "valid")


def _positions(track, times):
    valid = [r for r in track if len(r) >= 4 and 0 <= r[3] < 3000
             and 0 <= r[1] < 960 and 0 <= r[2] < 540 and math.isfinite(r[0])]
    if not valid:
        return np.full((len(times), 2), np.nan)
    rows = np.array(valid, dtype=float)
    if np.any(np.diff(rows[:, 0]) <= 0):
        raise ValueError("커서 시각은 중복 없이 증가해야 합니다.")
    p = rows[:, 1:3] / (960, 540)
    # Suppress isolated template mismatches, keeping genuine rapid moves.
    if len(p) >= 3:
        jump = np.linalg.norm(p[1:-1] - p[:-2], axis=1) > .12
        back = np.linalg.norm(p[2:] - p[:-2], axis=1) < .04
        bad = jump & back & ((rows[2:, 0] - rows[:-2, 0]) < .35)
        p[1:-1][bad] = (p[2:][bad] + p[:-2][bad]) / 2
    t = rows[:, 0]
    idx = np.searchsorted(t, times, side='right')
    left, right = np.maximum(0, idx - 1), np.minimum(len(t) - 1, idx)
    out = np.column_stack([np.interp(times, t, axis) for axis in p.T])
    gap = (t[right] - t[left] > .35) | (idx == len(t)) | (idx == 0)
    out[gap] = p[left[gap]]
    out[gap & ((times - t[left] > .35) | (times < t[0]))] = np.nan
    return out


def plan(fmap, track, windows, marks, width=3840, height=2160, fps=30, transition=.8):
    """windows: (first word s, last word end s, fallback canvas box, magnification).
    fmap: one edited-source time per output frame. Track: (source s, x960, y540, score).
    """
    if not len(fmap) or min(width, height, fps, transition) <= 0:
        raise ValueError("카메라 입력 길이와 화면 크기, fps, 전환 시간을 확인하세요.")
    n = len(fmap)
    times = np.arange(n) / fps
    pos = _positions(track, np.rint(np.asarray(fmap) * fps) / fps)
    valid = np.isfinite(pos).all(axis=1)
    dims = np.array([width, height], float)
    aim = np.full((n, 2), .5)
    crop = np.zeros(n)
    missing = 0
    previous = None
    for start, end, box, zoom in sorted(windows, key=lambda r: r[0]):
        if not (0 <= start < end and math.isfinite(end) and math.isfinite(zoom) and zoom > 1):
            raise ValueError(f"확대 구간과 배율을 확인하세요. {start}–{end} / {zoom}")
        lo = max(0, round((start - transition) * fps))
        hi = min(n, round((end + transition) * fps))
        if hi <= lo:
            continue
        # Connect neighbouring cues without pulling out to full frame between them.
        if previous and start - previous[1] < transition * 1.5:
            last, old = previous
            a, b = max(0, math.ceil(old*fps)), min(n, math.ceil(start*fps))
            if a < b:
                blend = np.linspace(0, 1, b-a, endpoint=False)
                blend = blend**2 * (3-2*blend)
                crop[a:b] = (1-blend)*(1-1/last) + blend*(1-1/zoom)
                aim[a:b] = aim[a-1] if a else .5
        if not previous or end > previous[1]:
            previous = (zoom, end)
        span = slice(lo, hi)
        v = np.clip((times[span] - start + transition) / transition, 0, 1)
        v = np.minimum(v, np.clip((end + transition - times[span]) / transition, 0, 1))
        v = v**3 * (10 - 15*v + 6*v**2)
        level = (1 - 1/zoom) * v
        use = level >= crop[span]
        target = np.array(box, float).reshape(2, 2).mean(axis=0) / dims
        aim[span][use] = target
        crop[span] = np.maximum(crop[span], level)
        if not valid[max(0, round(start*fps)):min(n, round(end*fps)+1)].any():
            missing += 1
    # Use pointer data in the enlarged view; pin narration targets while they are marked.
    aim[valid] = pos[valid]
    low = np.where(valid[:, None], np.maximum(pos * .74, pos - .035), 1.)
    high = np.where(valid[:, None], np.minimum(.26 + pos * .74, pos + .035), 0.)
    for m in marks:
        a = max(0, math.ceil(m['t0']*fps - 1e-7))
        b = min(n, math.floor(m['t1']*fps + 1e-7)+1)
        if b <= a:
            continue
        box = np.array(m["box"], float).reshape(2, 2) / dims
        aim[a:b] = box.mean(axis=0)
        low[a:b] = np.minimum(low[a:b], np.maximum(box[0]*.55, box[0] - .05))
        high[a:b] = np.maximum(high[a:b], np.minimum(.45+box[1]*.55, box[1] + .05))
    # Lock tiny movements. Slide the viewport toward edges without revealing outside pixels.
    anchor = aim[0].copy()
    for i, point in enumerate(aim):
        anchor += point - anchor - np.clip(point - anchor, -.024, .024)
        aim[i] = anchor
    pan = np.clip((aim - .16) / .68, 0, 1)
    # Anticipate boundary constraints before filtering. Every candidate in the
    # filter support must preserve the target at the current output frame.
    radius = max(1, round(.28 * fps))
    kernel = np.ones((2*radius+1, 1), np.uint8)
    denom = np.maximum(crop[:, None], 1e-9)
    left_bound = cv2.dilate(np.maximum(0, 1-(1-high)/denom), kernel)
    right_bound = cv2.erode(np.minimum(1, low/denom), kernel)
    fit = left_bound <= right_bound
    pan = np.where(fit, np.clip(pan, left_bound, right_bound), pan)
    for axis in range(2):
        pan[:, axis] = _smooth(pan[:, axis], radius)
    # If a fast jump or distant annotation makes the fixed scale impossible,
    # reduce the crop before the conflict and recover without clipping.
    limit = np.ones_like(pan)
    np.divide(np.maximum(0, low), pan, out=limit, where=pan > 1e-8)
    right = np.ones_like(pan)
    np.divide(np.maximum(0, 1-high), 1-pan, out=right, where=pan < 1-1e-8)
    cap = np.minimum(limit, right).min(axis=1).clip(0, 1)
    # Ignore constraints already met on an easing ramp.
    cap[cap >= crop-1e-8] = 1.
    envelope = cv2.erode(cap.reshape(-1, 1), kernel).ravel()
    crop = np.minimum(crop, _smooth(envelope, radius))
    views = np.column_stack((pan * crop[:, None] * dims, width * (1-crop)))
    return {"mode": "follow", "fps": fps, "views": views.round(6).tolist(),
            "untracked_windows": missing, "tracked_frames": int(valid.sum())}


def at(cam, t):
    return cam["views"][min(len(cam["views"])-1, max(0, round(t*cam["fps"])))]


def apply(frame, view):
    x, y, w = view
    height, width = frame.shape[:2]
    z = width / w
    if abs(z - 1) < 1e-9:
        return frame.copy()
    matrix = np.float64([[z, 0, -x*z], [0, z, -y*z]])
    return cv2.warpAffine(frame, matrix, (width, height), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
