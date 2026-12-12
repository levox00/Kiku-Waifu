import unittest
import numpy as np
from reveal_coverage import measure_reveal


class CoverageTest(unittest.TestCase):
    def test_registered_translation_and_known_material(self):
        front = np.zeros((6,7), bool)
        front[:3,:2] = True
        front[3:5,3:6] = True
        posed = np.zeros_like(front)
        posed[:-1,1:] = front[1:,:-1]
        backing = np.ones_like(front)
        backing[1,0] = backing[4,3] = False
        expected = np.ones_like(front)
        expected[4,3] = False
        actual = measure_reveal(front, posed, backing, expected)
        self.assertEqual(np.argwhere(actual["holes"]).tolist(), [[1,0]])
        self.assertEqual(actual["partial"].sum(), 0)
        np.testing.assert_array_equal(actual["covered"], front & ~posed & backing & expected)

    def test_antialias_and_neutral(self):
        front = np.array([[255,255,255,128]], dtype=np.uint8)
        under = np.array([[0,128,255,0]], dtype=np.uint8)
        expected = np.ones_like(front, dtype=bool)
        actual = measure_reveal(front, np.zeros_like(front), under, expected)
        self.assertEqual(actual["holes"].tolist(), [[True,False,False,True]])
        self.assertEqual(actual["partial"].tolist(), [[False,True,False,False]])
        self.assertFalse(measure_reveal(front,front,under,expected)["exposed"].any())


if __name__ == "__main__":
    unittest.main()
