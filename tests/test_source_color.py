import unittest

import numpy as np

from services.generation.source_color import _interior, _record_samples


class SourceColorTests(unittest.TestCase):
    def test_only_unique_aligned_texels_survive_including_later_meshes(self):
        bounds = {"x": 1, "y": 0, "width": 4, "height": 1}
        seen, selected = np.zeros(4, bool), np.zeros(4, bool)
        eligible = np.ones((1, 6), bool)
        _record_samples(np.array([[-1, 0, 1, 2, 1, -1]]), bounds, eligible, seen, selected)
        np.testing.assert_array_equal(selected, [True, False, True, False])
        _record_samples(np.array([[0, -1, -1, -1, 3, -1]]), bounds, eligible, seen, selected)
        np.testing.assert_array_equal(selected, [False, False, True, True])
        _record_samples(np.array([[-1, -1, -1, -1, 3, -1]]), bounds, ~eligible, seen, selected)
        np.testing.assert_array_equal(selected, [False, False, True, False])

    def test_translucent_hole_and_canvas_edge_excluded_from_interior(self):
        region = np.ones((7, 9), bool)
        region[3, 4] = False
        inside = _interior(region)
        self.assertFalse(inside[2:5, 3:6].any())
        self.assertFalse(inside[:, [0, -1]].any())
        self.assertFalse(inside[[0, -1], :].any())
        self.assertTrue(inside[1, 1])
