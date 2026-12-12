import unittest

from packages.runtime.parts import parts_manifest
from services.generation.layer_rig import _lineage


class PartsInventoryTests(unittest.TestCase):
    def test_fragment_identity_ignores_draw_order_including_matching_numeric_prefixes(self):
        for texture, part in [("07_blush", "07_blush_l"), ("9_blush", "10_blush_l")]:
            self.assertEqual(_lineage(part, texture, {}), {"generatedRecipe": "blush", "fragment": "blush_l"})
        originals = {"input-0007": ({"id": "prepared"}, "hash")}
        self.assertEqual(_lineage("input-0007_up", "input-0007", originals),
                         {"preparedLayerId": "prepared", "fragment": "up"})

    def test_provider_reindex_and_updated_texture_keep_instance_identity(self):
        def inventory(keys, digest):
            canvas = {"width": 9, "height": 13}
            graph = {"canvas": canvas, "regions": [{"id": "acc", "role": "accessory"}]}
            layers, tags, meshes = [], {}, []
            for index, name in enumerate(keys):
                ident = f"semantic-{index:03d}"
                tags[ident] = name
                layer = {"id": ident, "regionId": "acc", "rgba": {"assetId": ident, "sha256": digest},
                         "bounds": {"x": -2, "y": 3, "width": 5, "height": 7},
                         "lineage": {"preparedLayerId": ident, "fragment": "whole"}}
                layers.append(layer)
                meshes.append({"id": "mesh-" + ident, "layerId": ident, "deformerId": "head", "drawOrder": index})
            rig = {"layers": layers, "meshes": meshes, "canvas": canvas, "revisionId": digest}
            return parts_manifest({"jobId": "fixture", "input": {"primary": {"sha256": "source"}}},
                                  rig, graph, {"graph": graph, "layers": layers, "tags": tags},
                                  {"stagedInputSha256": "work"}, (9, 13), (13, 9))
        first = inventory(["hair clip", "earwear"], "a")
        second = inventory(["earwear", "hair clip"], "b")
        self.assertEqual(first["objects"], second["objects"])
        self.assertEqual(len(first["objects"]), 2)
        for original, revised in zip(first["elements"], second["elements"], strict=True):
            self.assertEqual(original["elementId"], revised["elementId"])
            self.assertEqual(original["objectId"], revised["objectId"])
            self.assertNotEqual(original["layerId"], revised["layerId"])
            self.assertNotEqual(original["texture"], revised["texture"])
            self.assertEqual(original["bboxXYXY"], [-2, 3, 3, 10])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            inventory(["clip", "clip"], "a")
