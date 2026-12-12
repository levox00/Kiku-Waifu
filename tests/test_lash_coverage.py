"""A mirrored independent portrait, with one observed and one overstated soft lash."""
from copy import deepcopy
from unittest import TestCase

import numpy as np
from PIL import Image

from packages.runtime.render import read_layer
from services.generation.ear_depth import infer_occlusion
from services.generation.lash_coverage import apply_coverage, apply_rig_coverage, revealed_lashes
from services.generation.see_through import PreparedLayers
from services.generation.source_color import _store_png


def portrait(mirror=False, *, hair=0, extra="", ear_alpha=255, edge=84):
    side, other = ("r", "l") if mirror else ("l", "r")
    layers, assets, tags, regions, tiles = [], {}, {}, [], {}
    source = Image.new("RGBA", (80, 56), "#eeeeee")

    def add(key, role, tag, xy, size, rgba):
        x, y = xy
        tile = Image.new("RGBA", size, rgba)
        if key == "line":
            # The outer two samples are below the pupil. The second sample is genuine.
            tile.putpixel((10, 9), (33, 39, 44, edge))
            tile.putpixel((9, 9), (33, 39, 44, edge))
            tile.putpixel((7, 0), (33, 39, 44, 255))
        if mirror:
            tile = tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            x = source.width-x-size[0]
        tags[key] = tag
        tiles[key] = (tile, (x, y))
        bounds = dict(x=x, y=y, width=size[0], height=size[1])
        layers.append(dict(id=key, regionId=key, bounds=bounds, rgba=_store_png(assets, key, tile)))
        regions.append(dict(id=key, role=role))

    add("skin", "face_base", "face", (10, 5), (60, 47), "#f8eee3")
    add("line", "eye_"+side, "eyelash-"+side, (47, 19), (14, 11), "#00000000")
    add("ear", "ear_"+side, "ears-"+side, (48, 26), (26, 13), (144, 92, 80, ear_alpha))
    add("a", "pupil_"+side, "irides-"+side, (49, 18), (7, 9), "#2c242f")
    add("b", "pupil_"+other, "irides-"+other, (24, 18), (7, 9), "#2c242f")
    if extra:
        add("cover", "accessory", extra, (57, 28), (1, 1), (250, 239, 230, 120))
    if hair:
        add("hair", "hair_front", "front hair", (57, 28), (1, 1), (92, 66, 65, hair))
    for key in ["ear", "skin", "line", "a", "b"]:
        tile, pos = tiles[key]
        source.alpha_composite(tile, pos)
    source.putpixel((22 if mirror else 57, 28), (248, 238, 227, 255))
    if hair:
        source.alpha_composite(*tiles["hair"])
    parts = PreparedLayers(dict(canvas=dict(width=80, height=56), regions=regions), layers, assets, tags, ())
    return parts, source


class LashCoverageTests(TestCase):
    def test_bound_preserves_real_stroke_and_never_zeros_coverage(self):
        for mirror in (True, False):
            with self.subTest(mirror=mirror):
                parts, source = portrait(mirror, hair=12)
                original = deepcopy(parts.assets)
                links = infer_occlusion(parts, source)
                self.assertEqual(len(links), 1)
                record, = revealed_lashes(parts, source, links)
                cell, = record["pixels"]
                self.assertEqual((cell["x"], cell["y"]), (22 if mirror else 57, 28))
                line = parts.layers[1]
                before = read_layer(line, parts.assets)
                after = apply_coverage(before, line["bounds"], record)
                self.assertEqual(parts.assets, original)
                a, b = np.array(before), np.array(after)
                np.testing.assert_array_equal(a[:, :, :3], b[:, :, :3])
                np.testing.assert_array_equal(a[:, :, 3] > 0, b[:, :, 3] > 0)
                self.assertEqual(np.count_nonzero(a != b), 1)
                self.assertTrue(0 < cell["alpha"] < 84)
                self.assertEqual(after.getpixel((4 if mirror else 9, 9))[3], 84)

    def test_uncertain_material_or_unverified_disclosure_is_untouched(self):
        for case in (dict(hair=130), dict(extra="jewel"), dict(extra="eyewhite-l"),
                     dict(ear_alpha=240), dict(edge=165)):
            with self.subTest(case=case):
                parts, source = portrait(**case)
                self.assertFalse(revealed_lashes(parts, source, [dict(rear="ear", front="skin")]))
        parts, source = portrait()
        self.assertFalse(revealed_lashes(parts, source, []))
        source.putpixel((57, 28), (248, 238, 227, 254))
        self.assertFalse(revealed_lashes(parts, source, [dict(rear="ear", front="skin")]))
        with self.assertRaises(ValueError):
            revealed_lashes(parts, source.crop((0, 0, 70, 50)), [])

    def test_coverage_within_the_color_bound_remains_unchanged(self):
        parts, source = portrait()
        source.putpixel((57, 28), (155, 150, 152, 255))
        self.assertFalse(revealed_lashes(parts, source, infer_occlusion(parts, source)))

    def test_rig_padding_and_invalid_rebinding(self):
        parts, source = portrait()
        record, = revealed_lashes(parts, source, infer_occlusion(parts, source))
        tile = read_layer(parts.layers[1], parts.assets)
        padded = Image.new("RGBA", (tile.width+4, tile.height+4))
        padded.paste(tile, (2, 2))
        assets = {}
        layer = dict(id="layer", regionId="line", bounds=dict(x=45, y=17, width=18, height=15),
                     rgba=_store_png(assets, "tile", padded),
                     lineage=dict(preparedLayerId="line", fragment="whole"))
        rig = dict(layers=[layer])
        with self.assertRaises(ValueError):
            apply_rig_coverage(dict(layers=[layer, dict(layer, id="other", lineage={})]),
                               parts.graph, assets, [record])
        apply_rig_coverage(rig, parts.graph, assets, [record])
        self.assertEqual(read_layer(layer, assets).getpixel((12, 11))[3], record["pixels"][0]["alpha"])
        with self.assertRaises(ValueError):
            apply_rig_coverage(rig, parts.graph, assets, [record])
        for bad in (dict(x=44), dict(alpha=0), dict(alpha=200), dict(rgba=[2, 3, 4, 5])):
            changed = deepcopy(record)
            changed["pixels"][0].update(bad)
            with self.assertRaises(ValueError):
                apply_coverage(padded, layer["bounds"], changed)
