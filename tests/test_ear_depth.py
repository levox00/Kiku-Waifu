"""Independent, local fixtures for the face/ear ownership decision."""
from unittest import TestCase

import numpy as np
from PIL import Image

from packages.runtime.render import read_layer
from services.generation.ear_depth import apply_rig_order, infer_occlusion, keep_hidden_ears, material_order
from services.generation.see_through import PreparedLayers
from services.generation.source_color import _store_png


def portrait(mirror=False, true_ear=False, ornament=False):
    """The ear has a thin visible tip beyond the face. The inner area lies under the eye."""
    side = "r" if mirror else "l"
    items = [("base", "face_base", "face", (10, 5, 70, 52), "#ffdead"),
             ("outer", "ear_" + side, "ears-" + side, (48, 26, 74, 39), "#bb8374"),
             ("eye", "pupil_" + side, "irides-" + side, (49, 18, 56, 27), "#313845"),
             ("other", "pupil_" + ("l" if mirror else "r"), "iris", (24, 18, 31, 27), "#313845")]
    if ornament:
        items.insert(1, ("jewel", "accessory", "earwear", (56, 28, 62, 33), "#00cecb"))
    layers, assets, tags, regions, material = [], {}, {}, [], []
    for ident, role, tag, (x, y, right, bottom), color in items:
        tile = Image.new("RGBA", (right-x, bottom-y), color)
        bounds = dict(x=80-right if mirror else x, y=y, width=tile.width, height=tile.height)
        regions.append(dict(id=ident, role=role))
        tags[ident] = tag
        layers.append(dict(id=ident, regionId=ident, rgba=_store_png(assets, ident, tile), bounds=bounds))
        material.append((ident, tag, bounds, tile))
    parts = PreparedLayers(dict(canvas=dict(width=80, height=56), regions=regions), layers, assets, tags, ())
    actual = material.copy()
    if not true_ear:
        actual.insert(0, actual.pop(2 if ornament else 1))
    return parts, material, composite(actual)


def composite(material):
    image = Image.new("RGBA", (80, 56), "#eeeeee")
    for _, _, rect, tile in material:
        image.alpha_composite(tile, (rect["x"], rect["y"]))
    return image


class EarDepthTests(TestCase):
    def test_move_the_entire_ear_preserving_its_visible_rim_on_either_side(self):
        for mirrored in (False, True):
            with self.subTest(mirrored=mirrored):
                parts, material, original = portrait(mirror=mirrored)
                initial = dict(parts.assets)
                decisions = infer_occlusion(parts, original)
                self.assertEqual(len(decisions), 1)
                self.assertEqual((decisions[0]["rear"], decisions[0]["front"]), ("outer", "base"))
                corrected = material_order(material, decisions)
                self.assertEqual(composite(corrected).tobytes(), original.tobytes())
                self.assertNotEqual(composite(material).tobytes(), original.tobytes())
                self.assertEqual(original.getpixel((8 if mirrored else 71, 31)), (187,131,116,255))
                self.assertEqual(parts.assets, initial)
                self.assertEqual(read_layer(parts.layers[1], parts.assets).tobytes(), material[1][3].tobytes())
                with self.assertRaises(ValueError):
                    material_order(corrected, decisions)

    def test_visible_ear_ornament_transparency_and_ambiguous_evidence_preserve_order(self):
        for variant in ["ear", "ornament", "transparent", "mixed", "unknown", "lateral", "detail"]:
            with self.subTest(variant=variant):
                parts, layers, source = portrait(true_ear=variant=="ear", ornament=variant=="ornament")
                if variant == "transparent":
                    source.putpixel((55, 27), (0,0,0,0))
                elif variant == "mixed":
                    source.paste(composite(layers).crop((48,26,59,39)), (48,26))
                elif variant == "unknown":
                    parts.graph["regions"][-1]["role"] = "other"
                elif variant == "lateral":
                    parts.layers[2]["bounds"]["x"] = 38
                elif variant == "detail":
                    source.putpixel((61,33), (187,131,116,255))
                self.assertEqual(infer_occlusion(parts,source), [])

    def test_rig_only_changes_stacking_and_preserves_existing_ties(self):
        parts, _, source = portrait()
        links = infer_occlusion(parts, source)
        layers = [dict(layer,lineage=dict(preparedLayerId=layer["id"],fragment="whole")) for layer in parts.layers]
        meshes = [dict(layerId=layer["id"], drawOrder=order) for layer,order in zip(layers,[5,9,10,10])]
        apply_rig_order(dict(layers=layers,meshes=meshes),parts.graph,links)
        self.assertEqual([m["drawOrder"] for m in meshes],[6,5,11,11])
        apply_rig_order(dict(layers=layers,meshes=meshes),parts.graph,links)
        self.assertEqual([m["drawOrder"] for m in meshes],[6,5,11,11])
        with self.assertRaises(ValueError):
            apply_rig_order(dict(layers=layers,meshes=meshes[:1]),parts.graph,links)

    def test_hidden_paint_requires_complete_opaque_cover_at_source_scale(self):
        parts, material, source = portrait()
        links = infer_occlusion(parts, source)
        for hole in (True,False):
            with self.subTest(hole=hole):
                cover = Image.new("RGBA",(160,112),"#ffdead")
                if hole:
                    cover.putpixel((102,65),(0,0,0,0))
                rows = [("face","face",dict(x=0,y=0),cover)]
                overrides = {}
                records = keep_hidden_ears(rows,material,links,cover.size,np.diag([.5,.5,1.]),overrides)
                if hole:
                    self.assertFalse(records or overrides)
                    self.assertEqual(len(rows),1)
                else:
                    self.assertEqual(records[0]["coveredBy"], ["face"])
                    self.assertEqual(rows[0][0],"outer")
                    self.assertEqual(overrides["outer"].getpixel((102,65)), (187,131,116,255))
                    self.assertEqual(overrides["outer"].getpixel((10,10)), (0,0,0,0))
                    self.assertEqual(rows[0][2]["x"],96)
                    self.assertFalse(keep_hidden_ears(rows,material,links,cover.size,np.diag([.5,.5,1.]),overrides))
