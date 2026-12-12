import unittest

import numpy as np
from PIL import Image

from packages.runtime.visibility import MIXED, _measure


class PoseVisibilityTests(unittest.TestCase):
    def test_interleaved_meshes_hole_and_translucent_foreground(self):
        labels = {"front": 1, "middle": 2, "back": 1}
        def plane(alphas):
            image = Image.new("RGBA", (5, 1))
            image.putalpha(Image.fromarray(np.array([alphas], dtype="uint8")))
            return image
        planes = [("front", plane([255, 0, 128, 128, 0])), ("middle", plane([255, 0, 128, 0, 0])),
                  ("back", plane([255, 0, 255, 255, 255]))]
        masks = {}
        def collect(label, coverage, visible):
            masks[label] = (coverage, visible)
        owners = _measure((5, 1), planes, labels, [1, 2, 3], collect)
        np.testing.assert_array_equal(owners, [[1, 0, MIXED, 1, 1]])
        a = 128 / 255
        np.testing.assert_allclose(masks[1][0], [[1, 0, 1, 1, 1]])
        np.testing.assert_allclose(masks[1][1], [[1, 0, a + (1-a)**2, 1, 1]])
        np.testing.assert_allclose(masks[2][0], [[1, 0, a, 0, 0]])
        np.testing.assert_allclose(masks[2][1], [[0, 0, a*(1-a), 0, 0]])
        self.assertFalse(any(m.any() for m in masks[3]))
