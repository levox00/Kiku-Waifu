import unittest
import numpy as np

from services.generation.hair_pitch import _safe_gain


class StrandPitchTest(unittest.TestCase):
    def test_limit_protects_both_windings_between_neutral_and_key(self):
        rest = np.array([[0.,0.],[1.,0.],[.2,3.]])
        end = rest + [[0.,0.],[0.,.5],[0.,1.]]
        dx = np.array([0.,-2.,1.])
        for triangle in ([[0,1,2]], [[0,2,1]]):
            gain = _safe_gain(rest, end, dx, triangle)
            self.assertGreater(gain, 0)
            self.assertLess(gain, 1)
            for t in np.linspace(0,1,201):
                old = rest+t*(end-rest)
                new = old.copy()
                new[:,0] += t*gain*dx
                area = lambda v: np.linalg.det(v[1:]-v[0])
                self.assertGreaterEqual(area(new)/area(old), .25-1e-12)
            self.assertEqual(_safe_gain(rest,end,np.zeros(3),triangle), 1)
