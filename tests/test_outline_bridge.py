import unittest

import numpy as np
from PIL import Image, ImageDraw

from services.generation.hair_fragments import split_visible_hair


def occluded_strands(gap, *, broken=False, transpose=False):
    size = 420, 350
    full = Image.new("RGBA", size)
    target = Image.new("L", size)
    bounds = (42, 102, 294, 315)
    ImageDraw.Draw(full).rounded_rectangle((105,35,382,245), radius=20, fill="#336f8a",
                                           outline="#f0ccb6", width=5)
    ImageDraw.Draw(full).rounded_rectangle(bounds, radius=20, fill="#89446e", outline="#f0ccb6", width=5)
    ImageDraw.Draw(target).rounded_rectangle(bounds, radius=20, fill=255)
    cut = full.copy()
    cover = (166, 107, 166+gap, 132)
    for image, fill in ((cut,(0,0,0,0)),(full,"#302b45"),(target,0)):
        ImageDraw.Draw(image).rectangle(cover, fill=fill)
        if broken:
            ImageDraw.Draw(image).rectangle((166+gap//2, 101, 168+gap//2, 106), fill=fill)
    if transpose:
        full, cut, target = (im.transpose(Image.Transpose.TRANSPOSE) for im in (full, cut, target))
    return full, cut, target


def measure_cut(gap, *, broken=False, transpose=False):
    source, cut, truth = occluded_strands(gap, broken=broken, transpose=transpose)
    parents = {}
    box = {"x":0, "y":0, "width":cut.width, "height":cut.height}
    rear, front = split_visible_hair([("paint","hair",box,cut)],parents,source=source)
    if parents[front[0]]["inferredInFrontOf"] != rear[0]:
        raise AssertionError("The test junction must identify the foreground material")
    layers = []
    for _, _, box, tile in (rear, front):
        plane = Image.new("RGBA", source.size)
        plane.paste(tile,(box["x"],box["y"]))
        layers.append(plane)
    assert Image.alpha_composite(*layers).tobytes() == cut.tobytes()
    bad = (np.asarray(layers[0].getchannel("A"))>0) & (np.asarray(truth)>0)
    if transpose:
        bad = bad.T
    return int(bad[102:107,166:167+gap].sum()), int(bad.sum())


class OutlineBridgeTests(unittest.TestCase):
    def test_occluded_fill_keeps_uninterrupted_foreground_stroke_on_both_axes(self):
        for transpose in (False,True):
            self.assertEqual(measure_cut(22, transpose=transpose)[0], 0)

    def test_distant_anchors_and_interrupted_strokes_remain_unbridged(self):
        for gap, broken in ((55,False),(22,True)):
            self.assertGreater(measure_cut(gap, broken=broken)[0], 0)
