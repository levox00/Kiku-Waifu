"""Independent, generated paint fields and motion invariants for the nose split."""
from copy import deepcopy
from io import BytesIO
import unittest

import numpy as np
from PIL import Image

from packages.runtime.render import RigRenderer, read_layer
from packages.schemas import validate
from services.generation.nose_material import add_backing, find_mark, refine_source_nose
from services.generation.nose_rig import separate_nose
from services.generation.source_artwork import source_cutouts
from services.generation.source_color import _store_png, transfer_source_color


def portrait():
    # A small off-axis two-tone stroke, two widely separated pupils and an off-centre mouth.
    skin = (130, 86, 65, 255)
    patch = Image.new("RGBA", (60, 33), skin)
    patch.paste((175, 125, 97, 255), (31, 12, 34, 14))
    patch.paste((68, 34, 25, 255), (33, 14, 35, 17))
    patch.paste((255, 190, 170, 255), (5, 14, 11, 19))
    return [
        ("face_base", 4, 3, Image.new("RGBA", (86, 82), skin)),
        ("nose", 16, 29, patch),
        ("pupil_l", 23, 27, Image.new("RGBA", (5, 6), "#05354a")),
        ("pupil_r", 65, 27, Image.new("RGBA", (5, 6), "#05354a")),
        ("mouth", 40, 56, Image.new("RGBA", (16, 3), "#792f55")),
    ]


def sample_rig():
    dims = {"width": 96, "height": 90}
    graph = {"kind": "CharacterGraph", "schemaVersion": 1, "id": "sample", "canvas": dims, "regions": []}
    vertices = [[0, 0], [96, 0], [0, 90], [96, 90]]
    rig = {"kind": "RigIR", "schemaVersion": 1, "id": "sample", "revisionId": "test", "canvas": dims,
           "layers": [], "meshes": [], "keyforms": [], "parameters": [
               {"id": "ParamAngleX", "minimum": -25, "default": 0, "maximum": 25},
               {"id": "body", "minimum": 0, "default": 0, "maximum": 1}],
           "deformers": [{"id": "head", "type": "warp", "parentId": None, "pivot": [48, 45],
                          "grid": {"rows": 2, "columns": 2, "points": vertices}}],
           "deformerKeyforms": [{"deformerId": "head", "coordinates": {"ParamAngleX": angle},
                                 "positions": (np.array(vertices) + [angle/5, 0]).tolist()}
                                for angle in (-25, 0, 25)]}
    assets = {}
    for i, (role, x, y, tile) in enumerate(portrait()):
        w, h = tile.size
        graph["regions"].append({"id": role, "role": role, "confidence": 1})
        rig["layers"].append({"id": role, "kind": "LayerAsset", "schemaVersion": 1, "regionId": role,
                              "bounds": {"x": x, "y": y, "width": w, "height": h},
                              "lineage": {"preparedLayerId": role, "fragment": "whole"},
                              "provenance": {"origin": "source_visible", "confidence": 1},
                              "rgba": _store_png(assets, role, tile)})
        points = [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
        rig["meshes"].append({"id": role, "layerId": role, "deformerId": "head", "vertices": points,
                              "uvs": [[0, 0], [1, 0], [1, 1], [0, 1]], "drawOrder": i,
                              "opacity": 1., "triangles": [[0, 1, 2], [0, 2, 3]]})
        for step in (0, 1):
            rig["keyforms"].append({"meshId": role, "coordinates": {"body": step},
                                    "positions": (np.array(points) + [0, 3*step]).tolist()})
    frame = RigRenderer(validate(rig), assets).frame({}).image
    transfer_source_color(rig, assets, frame)
    return rig, graph, assets


class NoseMaterialTests(unittest.TestCase):
    def test_transparent_gutter_tracks_nearest_ink_without_extending_coverage(self):
        rig, graph, assets = sample_rig()
        separate_nose(rig, graph, assets)
        layer = rig["layers"][-1]
        self.assertEqual(layer["lineage"]["fragment"], "nose-mark")
        tex = np.asarray(read_layer(layer, assets))
        ink = tex[:, :, 3] > 0
        self.assertEqual(int(ink.sum()), 12)
        self.assertFalse(ink[[0, -1], :].any() or ink[:, [0, -1]].any())
        with Image.open(BytesIO(assets[layer["registeredRgbMask"]["assetId"]])) as mask:
            np.testing.assert_array_equal(ink, np.asarray(mask, dtype=bool))
        points = np.argwhere(ink)
        for y, x in np.argwhere(~ink):
            distances = ((points - (y, x))**2).sum(axis=1)
            colors = tex[ink, :3][distances == distances.min()]
            self.assertTrue((colors == tex[y, x, :3]).all(axis=1).any(), (x, y))

    def test_move_only_the_small_mark_and_inherit_body_keys(self):
        rig, graph, assets = sample_rig()
        old = RigRenderer(rig, assets)
        separate_nose(rig, graph, assets)
        validate(graph)
        new = RigRenderer(validate(rig), assets)
        layer = rig["layers"][-1]
        self.assertEqual(layer["lineage"]["fragment"], "nose-mark")
        self.assertEqual(layer["parentId"], "nose")
        self.assertEqual(new.frame({}).image.tobytes(), old.frame({}).image.tobytes())
        with Image.open(BytesIO(assets[layer["registeredRgbMask"]["assetId"]])) as mask:
            self.assertEqual(np.count_nonzero(mask), 12)
        skin = rig["layers"][1]
        with Image.open(BytesIO(assets[skin["registeredRgbMask"]["assetId"]])) as mask:
            copied = np.asarray(mask)
            self.assertFalse(copied[12:14, 31:34].any())
            self.assertFalse(copied[14:17, 33:35].any())
            self.assertTrue(copied[14:17, 31:33].all())
        self.assertEqual(read_layer(skin, assets).getpixel((33, 15)), (130, 86, 65, 255))
        for sign in (-1, 1):
            pose = {"ParamAngleX": sign*25, "body": 1}
            before, after = old.frame(pose), new.frame(pose)
            for ident, mesh in before.pose.meshes.items():
                np.testing.assert_array_equal(mesh.vertices, after.pose.meshes[ident].vertices)
            x, y, _, _ = new.layer_view(pose, layer["id"], "solo").image.getbbox()
            self.assertGreater(sign*(x - 47 - sign*5), 1)
            self.assertEqual(y, 44)
            self.assertEqual(after.image.getpixel((49 + sign*5, 47)), (130, 86, 65, 255))
            self.assertEqual(after.image.getpixel((22 + sign*5, 48)), (255, 190, 170, 255))
        state = deepcopy((rig, graph, assets))
        separate_nose(rig, graph, assets)
        self.assertEqual(state, (rig, graph, assets))

    def test_ambiguous_paint_and_partial_ownership_leave_the_rig_untouched(self):
        for case in ("no-mark", "second-detail", "edge", "missing-eye", "already-cut"):
            with self.subTest(case=case):
                pixels = np.array(portrait()[1][3])
                allowed = np.ones(pixels.shape[:2], dtype=bool)
                eyes = [np.array([9.5, 1.]), np.array([51.5, 1.])]
                if case == "no-mark":
                    pixels[12:17, 31:35] = pixels[10, 30]
                if case == "second-detail":
                    pixels[12:14, 26:28] = (34, 22, 21, 255)
                if case == "edge":
                    allowed[14, 32] = False
                if case == "missing-eye":
                    eyes[0] = None
                if case == "already-cut":
                    allowed[:, :25] = allowed[:, 37:] = False
                self.assertIsNone(find_mark(pixels, allowed, eyes, np.array([32, 28.5])))
        for field in ("mask", "mapping", "axis", "clipped"):
            rig, graph, assets = sample_rig()
            if field == "mask":
                del rig["layers"][1]["registeredRgbMask"]
            elif field == "mapping":
                rig["meshes"][1]["uvs"][1] = [.9, 0]
            elif field == "axis":
                rig["keyforms"][2]["coordinates"] = {"ParamAngleX": 0}
            else:
                rig["meshes"][2]["maskMeshIds"] = ["nose"]
            original = deepcopy((rig, graph, assets))
            separate_nose(rig, graph, assets)
            self.assertEqual(original, (rig, graph, assets))

    def test_source_registration_backing_and_composition(self):
        source = Image.new("RGBA", (192, 180))
        owners = np.zeros((180, 192), np.int32)
        entries = []
        order = []
        for label, (role, x, y, tile) in enumerate(portrait(), 1):
            tag = {"face_base": "face", "pupil_l": "irides-l", "pupil_r": "irides-r"}.get(role, role)
            source.paste(tile.resize((tile.width*2, tile.height*2), Image.Resampling.NEAREST), (2*x, 2*y))
            owners[2*y:2*(y+tile.height), 2*x:2*(x+tile.width)] = label
            entries.append((role, tag, {"x": x, "y": y}, tile))
            order.append(role)
        info = refine_source_nose(source, owners, entries, order, np.diag([.5, .5, 1.]))
        self.assertEqual(info["inferredPixels"], 48)
        cuts = list(source_cutouts(source, owners, entries, {}))
        overrides = add_backing(cuts, info, source.size)
        self.assertEqual(overrides[info["backing"]].getpixel((99, 89)), (130, 86, 65, 255))
        result = Image.new("RGBA", source.size)
        for _, _, box, tile in cuts:
            result.alpha_composite(tile, (box["x"], box["y"]))
        self.assertEqual(result.tobytes(), source.tobytes())
