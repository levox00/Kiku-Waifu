import unittest

import numpy as np

from services.generation.garment import garment_region


class GarmentRegionTests(unittest.TestCase):
    def test_only_connected_neck_adjacent_cloth_is_returned(self):
        labels = np.zeros((36, 34), dtype="uint8")
        labels[1:12, 12:22] = 4
        labels[12:17, 15:19] = 3
        labels[17:27, 4:30] = 2
        labels[29:, 2:32] = 2
        region, observed = garment_region(labels, np.full_like(labels,255))
        self.assertEqual(observed, "bottomwear")
        self.assertEqual(region.sum(), 260)
        self.assertFalse(region[29:].any())
        labels[17:27] = 0
        self.assertIsNone(garment_region(labels, np.full_like(labels,255)))

    def test_hidden_neck_cannot_confirm_a_body_attachment(self):
        labels = np.zeros((30, 30), dtype="uint8")
        labels[1:10, 10:20] = 4
        labels[10:15, 13:17] = 3
        labels[15:28, 4:26] = 1
        alpha = np.where(labels == 3, 0, 255).astype("uint8")
        self.assertIsNone(garment_region(labels, alpha))
