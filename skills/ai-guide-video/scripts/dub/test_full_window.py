"""Regression tests for full-window tutorials. Run from scripts/dub."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import build_review_03 as review
import sync_render2 as render

ROOT = Path(__file__).resolve().parents[1]


class FullWindowTests(unittest.TestCase):
    def test_practice_without_diagram(self):
        rows = [dict(id=i, edit=i, stage=k) for i, k in enumerate(('overview','practice','result'))]
        review.validate(rows, 'practice')
        with self.assertRaises(ValueError):
            review.validate(rows[:-1], 'practice')
        rows += [dict(id=3, edit=3, stage='concept', narration='연결합니다.',
                      motions=[dict(cue='연결', object='저장소', before='독립', after='연결')]),
                 dict(id=4, edit=4, stage='recap')]
        review.validate(rows, 'mixed')
        with self.assertRaises(ValueError):
            review.validate(rows[:-1] + [dict(id=5, edit=5, stage='practice'),
                                         dict(id=6, edit=6, stage='recap')], 'mixed')

    def test_implicit_camera_stays_full(self):
        cfg = SimpleNamespace(ZOOMS=[('a','x','y',[5,10,120,150],2)])
        full = (0., 0., float(render.W))
        self.assertEqual(render.plan_zooms([], cfg, [dict(id='a')]), [(0.,full,full)])

    def test_draft_to_focus_preserves_marks_without_zoom(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            draft = dict(id='a',start=0,end=2,narration='눌러 확인합니다.',
                         marks=[dict(phrase='눌러',box_grid=[10,10,30,30],mark='box',nosync=True)],
                         zooms=[dict(p0='눌러',p1='확인',box_grid=[10,10,30,30],z=2)])
            (d/'draft').write_text(json.dumps(draft))
            (d/'track').write_text('[]')
            (d/'focus_parts.json').write_text(json.dumps({'01':dict(video='test',dir='.',track='track',kx=1,ky=1,ox=0)}))
            def call(name,*args):
                subprocess.run([sys.executable,'-B',ROOT/'focus'/name,*args],cwd=d,check=True,
                               stdout=subprocess.PIPE,env=dict(os.environ,GV_NARR_DIR=td,GV_FOCUS_PARTS=str(d/'focus_parts.json')))
            call('draft2spec.py','draft','--scenes','scenes','--spec','spec.py')
            spec=runpy.run_path(str(d/'spec.py'))
            self.assertEqual((spec['CAMERA_MODE'],spec['ZOOMS']),('off',[]))
            for spec_name in ('spec.py','legacy.py'):
                (d/'legacy.py').write_text('S='+repr(spec['S'])+'\nZOOMS=[("a","눌러","확인",(10,10,30,30),2,0)]\n')
                call('build_focus.py','01','scenes',spec_name,'focus.py')
                result=runpy.run_path(str(d/'focus.py'))
                self.assertEqual((result['CAMERA_MODE'],result['ZOOMS'],result['REFRAMES']),('off',[],[]))
                self.assertEqual(len(result['MARKS']),1)

    def test_all_corners_survive_encoding(self):
        build=runpy.run_path(str(ROOT/'edit'/'render.py'))['build']
        with patch.dict(os.environ,RENDER_CROP=''):
            for w,h in ((1280,820),(1920,962),(640,1000),(1920,1080)):
                with self.subTest(size=(w,h)):
                    graph,_=build(w,h,[(0.,1.)],[])
                    video=(f'color=c=white:s={w}x{h}:r=30:d=0.2,'
                           'drawbox=x=0:y=0:w=iw:h=ih:color=red:t=14')
                    raw=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',video,
                        '-filter_complex',graph,'-map','[v]','-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
                    frame=np.frombuffer(raw,'uint8').reshape(2160,3840,3)
                    scale=min(3840/w,2160/h)
                    dx,dy=round((3840-w*scale)/2),round((2160-h*scale)/2)
                    for y in (dy+6,2153-dy):
                        for x in (dx+6,3833-dx):
                            red,green,blue=frame[y,x]
                            self.assertTrue(red>200 and green<55 and blue<55)
                    self.assertTrue(np.all(frame[1080,1920]>230))


if __name__ == '__main__':
    unittest.main()
