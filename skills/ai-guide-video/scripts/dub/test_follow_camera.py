"""Run with the same Python environment as sync_render2.py."""
import json
import unittest
from types import SimpleNamespace
import numpy as np
import follow_camera as camera
import sync_render as sr
import sync_render2 as render


class CameraTest(unittest.TestCase):
    times = np.arange(300) / 30
    box = [190, 758, 1062, 918]
    windows = [(1.4, 8, box, 1.8)]

    def test_path_and_ocr(self):
        track = [[k/10, min(959, max(0, (k-20)*16)), 230, 1] for k in range(100)]
        m = {"t0": 1.4, "t1": 1.9, "box": self.box}
        c = camera.plan(self.times, track, self.windows, [m])
        views = np.array(c["views"])
        xy, wh = views[:, :2], views[:, 2:] * [1, 9/16]
        self.assertTrue(np.all(xy >= 0) and np.all(xy + wh <= [3840.001, 2160.001]))
        self.assertTrue(np.allclose(views[[0, -1]], [0, 0, 3840]))
        self.assertTrue(np.allclose(views[42:241, 2], 3840/1.8))
        tip = np.array(track)[:, 1:3] * 4
        self.assertTrue(np.all(tip >= xy[::3]-.01) and np.all(tip <= (xy+wh)[::3]+.01))
        stored = json.loads(json.dumps(c))
        self.assertTrue(all(sr.view_at(stored, k/30) == v for k, v in enumerate(c["views"])))

    def test_missing_and_jitter(self):
        c = camera.plan(self.times, [[2, 20, 150, 3000]], self.windows, [])
        self.assertEqual(c["untracked_windows"], 1)
        track = [[k/10, 500 + k%2, 250, 1] for k in range(100)]
        track[30][1] = 900
        c = camera.plan(self.times, track, self.windows, [])
        self.assertLess(np.ptp(np.array(c["views"])[60:220, 0]), .01)

    def test_mark_and_join(self):
        track = [[k/10, 160, 214, 1] for k in range(100)]
        m = {"t0": 2, "t1": 3, "box": [2550, 1100, 3350, 1730]}
        c = camera.plan(self.times, track, self.windows, [m])
        for x, y, w in c["views"][60:91]:
            self.assertTrue(x <= 2550 and x+w >= 3350 and y <= 1100 and y+w*9/16 >= 1730)
        windows = [(1.5, 3., self.box, 1.7), (3.75, 6., self.box, 1.7)]
        c = camera.plan(self.times, track, windows, [])
        self.assertTrue(np.allclose(np.array(c["views"])[90:113, 2], 3840/1.7))

    def test_modes_and_hold(self):
        units = [dict(scene='A', text='시작 끝', T=0, cs=0, c0=0, c1=4,
                      st=[1.6, 2., 3., 7.9], en=[1.8, 2.1, 3.1, 8.])]
        cfg = SimpleNamespace(ZOOMS=[('A', '시작', '끝', [100, 100, 190, 185], 1.8)])
        scenes = [dict(id='A')]
        self.assertIsInstance(render.plan_zooms(units, cfg, scenes), list)
        cfg.CAMERA_MODE = 'off'
        self.assertEqual(len(render.plan_zooms(units, cfg, scenes)), 1)
        cfg.CAMERA_MODE = 'follow'
        hold = self.times.copy()
        hold[98:150] = self.times[98]
        hold[150:] = self.times[98:248]
        track = [[i/10, 200+i*6, 290, 0] for i in range(100)]
        c = render.plan_zooms(units, cfg, scenes, hold, track)
        self.assertLess(np.ptp(np.array(c["views"])[112:138, 0]), .01)


if __name__ == "__main__":
    unittest.main()
