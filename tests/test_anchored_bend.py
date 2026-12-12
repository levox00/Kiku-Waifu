import unittest
import numpy as np
from services.generation.anchored_bend import bend_keyforms


class AnchoredBendTest(unittest.TestCase):
    def test_slanted_attachment_and_reversed_order(self):
        roots = [[11,10],[15,14]]
        pts = np.array([*roots,[13,12],[11,8],[9,16],[5,20]],dtype=float)
        mesh = {"id":"ribbon","vertices":pts}
        keys = bend_keyforms(mesh,"swing",roots,pts[-1],(3,-2))
        self.assertEqual(keys,bend_keyforms(mesh,"swing",roots[::-1],pts[-1],(3,-2)))
        for key in keys:
            dx = key["coordinates"]["swing"]
            shifts = np.array(key["positions"])-pts
            np.testing.assert_allclose(shifts[:4],0,atol=1e-10)
            np.testing.assert_allclose(shifts[-1],np.array([3,-2])*dx)
            np.testing.assert_allclose(shifts[4],np.array([3,-2])*dx*0.3125)

    def test_degenerate_anchor(self):
        with self.assertRaises(ValueError):
            bend_keyforms({"id":"m","vertices":[[0,0]]},"swing",[[0,0],[1,1]],[3,3],[2,1])
