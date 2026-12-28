import unittest
from types import SimpleNamespace
import numpy as np
import guided_camera as guided
import sync_render as sr
import sync_render2 as render


class TestGuided(unittest.TestCase):
    times = np.arange(360)/30
    track = [[k/30, (k*7)%960, 260, 0] for k in range(360)]
    left = (400,850,800,1200)
    right = (3020,850,3460,1200)
    windows = [(1,10,left,2,'A')]

    def plan(self, targets=(), windows=None, track=None, enabled=True):
        marks = [dict(scene='A',phrase=str(i),t0=t,t1=t+.6,box=b) for i,(t,b) in enumerate(targets)]
        moves = [('A',m['phrase']) for m in marks] if enabled else []
        return guided.plan(self.times,self.track if track is None else track,
                           self.windows if windows is None else windows,marks,moves,
                           (3840,2160),30,sr.view_rect)

    def test_hold(self):
        c=self.plan([(3,(1050,900,1400,1200))])
        self.assertEqual(c['decisions'][0]['action'],'hold')
        self.assertEqual(len(set(map(tuple,c['views'][30:301]))),1)
        self.assertEqual(c['views'][0],c['views'][-1])

    def test_one_move_at_word(self):
        track=[[k/30,800,250,0] for k in range(360)]
        c=self.plan([(4,self.right)],track=track)
        v=np.asarray(c['views'])
        self.assertTrue(c['decisions'][0]['cursor'])
        self.assertEqual(c['notes'],[])
        self.assertTrue(np.all(np.diff(v[96:121,0])>0))
        self.assertTrue(np.all(v[120:300]==v[120]))
        self.assertTrue(np.all(v[30:301,2]==1920))
        self.assertTrue(v[120,0]+1920>=3460)
        self.assertTrue(np.all(v[:,:2]>=0))
        self.assertTrue(np.all(v[:,0]+v[:,2]<=3840.0001))
        self.assertTrue(np.all(v[:,1]+v[:,2]*9/16<=2160.0001))

    def test_missing_and_clipping(self):
        c=self.plan([(4,self.right)],track=[])
        self.assertEqual(c['untracked_windows'],1)
        self.assertTrue(any('도착 미확인' in n for n in c['notes']))
        c=self.plan([(4,self.right)],enabled=False)
        self.assertTrue(any('강조 잘림' in n for n in c['notes']))

    def test_reversals_and_gaps(self):
        c=self.plan([(3,self.right),(5,self.left),(7,self.right)])
        self.assertTrue(any('좌우 반전' in n for n in c['notes']))
        c=self.plan(windows=[(1,2,self.left,2,'A'),(4,6,self.right,2,'A')])
        self.assertTrue(any('배율 전환' in n for n in c['notes']))
        self.assertTrue(any('재확대' in n for n in c['notes']))

    def test_bad_cues(self):
        with self.assertRaises(ValueError):
            self.plan([(1.1,self.right)])
        with self.assertRaises(ValueError):
            self.plan([(11,self.right)])
        with self.assertRaises(ValueError):
            self.plan(windows=self.windows*2)

    def test_renderer(self):
        text='여기서 대상 확인'
        u=[dict(scene='A',text=text,T=0,cs=0,c0=0,c1=len(text),
                st=[i+1 for i in range(len(text))],en=[i+1.3 for i in range(len(text))])]
        cfg=SimpleNamespace(CAMERA_MODE='guided',ZOOMS=[('A','여기','확인',[100,200,190,285],1.8)],
                            REFRAMES=[('A','대상')],MARKS=[('A','대상',[820,200,910,285],'box')])
        sc=[dict(id='A')]
        c=render.plan_zooms(u,cfg,sc,self.times,self.track,render.plan_marks(u,cfg,sc))
        self.assertEqual(c['decisions'][0]['at'],5)
        self.assertEqual(c['decisions'][0]['action'],'pan')
        self.assertEqual(sr.view_at(c,5),c['views'][150])
        self.assertTrue(np.allclose(c['views'][30][2],3840/1.8))
        self.assertEqual(c['views'][-1],[0,0,3840])


if __name__=='__main__':
    unittest.main()
