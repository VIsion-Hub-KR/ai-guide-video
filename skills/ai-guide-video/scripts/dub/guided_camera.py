"""Narration-led framing. A pointer alone never starts a camera move."""
import math
import numpy as np
from follow_camera import _positions


def plan(fmap, track, windows, marks, reframes, canvas, fps, rect, transition=.8):
    """Work in output seconds and canvas pixels. Windows include scene ID.
    Each authorized move ends at a marked word. Zoom-out follows the last word.
    """
    width, height = canvas
    full = np.array([0., 0., width])
    times = np.arange(len(fmap)) / fps
    views = np.tile(full, (len(times), 1))
    if not len(times):
        raise ValueError("빈 프레임 시간표")
    pos = _positions(track, np.rint(np.asarray(fmap) * fps) / fps) * canvas
    keys = [tuple(key) for key in reframes]
    if len(keys) != len(set(keys)):
        raise ValueError("REFRAMES 구절 중복")
    notes, events, turns, boundaries = [], [], [], []
    missing = 0
    windows = sorted(windows, key=lambda w: w[0])
    selected = [[] for _ in windows]
    for sid, phrase in keys:
        hits = [m for m in marks if (m['scene'], m['phrase']) == (sid, phrase)]
        if len(hits) != 1:
            raise ValueError(f"강조 대상을 하나 지정하세요. {sid} {phrase}")
        mark = hits[0]
        idx = [i for i, (a,b,_,_,scene) in enumerate(windows)
               if scene == sid and a <= mark['t0'] <= b]
        if len(idx) != 1:
            raise ValueError(f"확대 구간 밖의 이동입니다. {sid} {phrase}")
        selected[idx[0]].append(mark)

    def contains(view, box):
        x, y, w = view
        l, t, r, b = box
        return x <= l and y <= t and r <= x+w and b <= y+w*height/width

    def ramp(a, b, src, dst):
        if b <= a:
            return
        i, j = np.searchsorted(times, [a,b])
        t = ((times[i:j]-a)/(b-a))[:,None]
        views[i:j] = src + (dst-src)*(t**3*(10-15*t+6*t*t))

    for i, (a,b,box,z,sid) in enumerate(windows):
        if not (0 <= a < b and math.isfinite(b) and math.isfinite(z) and z > 1):
            raise ValueError(f"잘못된 확대 구간 또는 배율. {sid}")
        prev = windows[i-1][1] if i else None
        nxt = windows[i+1][0] if i+1 < len(windows) else None
        if prev is not None and prev > a:
            raise ValueError(f"겹치는 확대 구간을 합치세요. {sid}")
        start = max(0., a-transition, (prev+a)/2 if i else 0.)
        end = min(b+transition, (b+nxt)/2 if nxt is not None else b+transition)
        if i and a-prev < 3:
            notes.append(f"{sid} {a:.2f}초 · 재확대 간격 {a-prev:.2f}초. 통합 또는 전체 고정 검토")
        if i and a-prev < 2*transition:
            notes.append(f"{sid} {a:.2f}초 · 전환 시간이 부족합니다. 구간을 다시 지정하세요.")
        boundaries.extend([(start+a)/2, (end+b)/2])
        view = np.asarray(rect(box, z), dtype=float)
        if not contains(view, box):
            notes.append(f"{sid} {a:.2f}초 · 첫 대상이 잘립니다. 상자 또는 배율 확인")
        lo, hi = np.searchsorted(times, [a,b])
        if not np.isfinite(pos[lo:hi]).all(axis=1).any():
            missing += 1
        ramp(start, a, full, view)
        held = a
        for mark in sorted(selected[i], key=lambda m: m['t0']):
            at, target = mark['t0'], mark['box']
            event = dict(scene=sid, phrase=mark['phrase'], at=at)
            events.append(event)
            if contains(view, target):
                event['action'] = 'hold'
                continue
            # Use the tip only at arrival, and only inside the intended target.
            # Passing over other elements must not drag the camera.
            tip = pos[min(len(pos)-1, round(at*fps))]
            goal = np.asarray(rect(target,z), dtype=float)
            if (np.all(tip >= target[:2]) and np.all(tip <= target[2:])):
                pointed = np.asarray(rect((*tip,*tip),z), dtype=float)
                if contains(pointed, target):
                    goal = pointed
                    event['cursor'] = True
            if not event.get('cursor'):
                notes.append(f"{sid} {at:.2f}초 · 커서 도착 미확인 또는 대상 잘림. 지정 상자 사용")
            if not contains(goal,target):
                raise ValueError(f"{sid} {at:.2f}초 · 대상이 화면보다 큽니다. 배율을 낮추세요.")
            if at-held < transition-1e-7:
                raise ValueError(f"{sid} {at:.2f}초 · 이동 여유가 없습니다. 두 대상을 함께 담으세요.")
            cut = at-transition
            views[np.searchsorted(times,held):np.searchsorted(times,cut)] = view
            ramp(cut, at, view, goal)
            delta = (goal[0]-view[0])/view[2]
            if abs(delta) >= .1:
                turns.append((at, math.copysign(1,delta)))
            event.update(action='pan', start=cut)
            held, view = at, goal
        views[np.searchsorted(times,held):hi] = view
        ramp(b,end,view,full)
        turns.append((b,0))
    for x,y in zip(boundaries, boundaries[3:]):
        if y-x <= 10:
            notes.append(f"{x:.2f}초부터 10초 안에 배율 전환 4회 이상")
    for (a,d),(_,e),(b,f) in zip(turns,turns[1:],turns[2:]):
        if b-a <= 10 and d*e < 0 and e*f < 0:
            notes.append(f"{a:.2f}초부터 10초 안에 큰 좌우 반전 2회")
    for mark in marks:
        lo,hi = np.searchsorted(times,[mark['t0'],mark['t1']])
        for k in range(lo,hi):
            if views[k,2] < width and not contains(views[k],mark['box']):
                notes.append(f"{mark['scene']} {times[k]:.2f}초 · 강조 잘림 확인 · {mark['phrase']}")
                break
    return dict(mode='guided', fps=fps, views=views.round(6).tolist(), decisions=events,
                notes=notes, untracked_windows=missing,
                tracked_frames=int(np.isfinite(pos).all(axis=1).sum()))
