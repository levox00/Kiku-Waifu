import unittest
from hashlib import sha256
from io import BytesIO

from PIL import Image

from packages.runtime.render import RigRenderer
from test_schemas import fixture_documents


class PosedInspectionTest(unittest.TestCase):
    def mask_fixture(self):
        rig = fixture_documents()["RigIR"]
        layer, mesh = rig["layers"][0], rig["meshes"][0]
        rig.update(layers=[], meshes=[], keyforms=[], deformers=[])
        assets = {}
        for order, (ident, color, side) in enumerate((
                ("back", (0, 0, 200, 255), 50), ("mask", (255, 0, 0, 128), 15),
                ("front", (0, 240, 0, 255), 30))):
            png = BytesIO()
            Image.new("RGBA", (64, 64), color).save(png, "PNG")
            assets[ident] = png.getvalue()
            rig["layers"].append(dict(layer, id=ident, rgba={"assetId": ident, "sha256": sha256(assets[ident]).hexdigest()}))
            rig["meshes"].append(dict(mesh, id=ident, layerId=ident, deformerId=None, drawOrder=order,
                                      vertices=[[0, 0], [side, 0], [0, side]]))
        rig["meshes"][2]["maskMeshIds"] = ["mask"]
        return rig, assets

    def test_solo_retains_external_clip_and_hidden_mask_still_clips(self):
        rig, assets = self.mask_fixture()
        renderer = RigRenderer(rig, assets)
        solo = renderer.layer_view({}, "front", "solo").image
        self.assertEqual(solo.getpixel((3, 3)), (0, 240, 0, 128))
        self.assertEqual(solo.getpixel((14, 8))[3], 0)
        self.assertEqual(renderer.layer_view({}, "back", "visible").image.getpixel((3, 3))[0], 63)
        self.assertEqual(renderer.layer_view({}, "mask", "hide").image.getpixel((3, 3)), (0, 120, 100, 255))
        self.assertEqual(renderer.pick_layer({}, 3, 3), "front")
        self.assertEqual(renderer.pick_layer({}, 14, 8), "back")
        self.assertIsNone(renderer.pick_layer({}, 63, 63))
        self.assertIsNone(renderer.pick_layer({}, -1, 0))

    def test_overlapping_mask_sources_follow_geometry_through_clipping_and_fade(self):
        rig, assets = self.mask_fixture()
        back, first, front = rig["meshes"]
        back["vertices"] = [[40, 40], [60, 40], [40, 60]]
        first["maskMeshIds"] = ["back"]
        second = dict(first, id="moving-mask", opacity=0, maskMeshIds=[])
        rig["meshes"].append(second)
        front["maskMeshIds"] = ["mask", "moving-mask"]
        rig["keyforms"] = [
            {"meshId": "moving-mask", "coordinates": {"head.x": value},
             "positions": [[x + shift, y] for x, y in second["vertices"]]}
            for value, shift in ((0, 0), (1, 14))
        ]
        renderer = RigRenderer(rig, assets)
        for value, expected in ((0, 192), (1, 128), (0, 192)):
            pose = {"head.x": value}
            target = renderer.layer_view(pose, "front", "solo").image
            self.assertEqual(target.getpixel((3, 3))[3], expected)
            self.assertEqual(renderer.frame(pose).image.getpixel((3, 3))[3], expected)
            self.assertEqual(renderer.layer_view(pose, "mask", "solo").image.getpixel((3, 3))[3], 0)
