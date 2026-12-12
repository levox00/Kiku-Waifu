import copy
import sys
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from packages.runtime.pose import evaluate_pose
from packages.runtime.render import read_layer, render_frame
from packages.schemas import ContractError, validate
from services.generation.eye_yaw import project_far_eye
from services.generation.layer_rig import _crop_uvs, _texture_box, build_layer_rig


ROOT = Path(__file__).resolve().parents[1]
from services.generation.creator import RESEARCH
UPSTREAM = RESEARCH / "upstream" / "image2live2d" / "src"
BLINK = {"ParamEyeLOpen": 0, "ParamEyeROpen": 0}
HALF_BLINK = dict.fromkeys(BLINK, 0.5)
STATES = {
    "neutral": {},
    "half-blink": HALF_BLINK,
    "closed": BLINK,
    "turn": {"ParamAngleX": 30},
    "speak": {"ParamMouthOpenY": 1},
    "combined": BLINK | {"ParamAngleX": 30, "ParamMouthOpenY": 1},
}


def fixture(control):
    """Draw two independent portraits with explicit cropped layer bounds."""
    if control:
        width, height = 152, 144
        left, right = (45, 59, 64, 69), (89, 55, 110, 67)
        shapes = [
            ("torso", "polygon", [(17, 143), (41, 112), (106, 101), (141, 122), (149, 143)], "#66785f"),
            ("neck", "rectangle", (56, 83, 92, 113), "#d8a57e"),
            ("ear_r", "ellipse", (113, 56, 137, 82), "#c88c6e"),
            ("face_base", "polygon", [(30, 55), (54, 17), (99, 18), (129, 42), (125, 80),
                                      (104, 100), (72, 108), (43, 88)], "#d8a57e"),
            ("mouth", "ellipse", (68, 84, 89, 92), "#8f3850"),
            ("hair_front", "polygon", [(31, 57), (33, 22), (54, 10), (110, 13), (125, 31),
                                        (114, 55), (84, 35), (62, 49), (49, 42)], "#6e393c"),
        ]
    else:
        width, height = 136, 152
        left, right = (43, 57, 57, 65), (76, 57, 90, 65)
        shapes = [
            ("torso", "rounded_rectangle", (13, 101, 114, 148), "#3f6891"),
            ("neck", "rectangle", (51, 82, 82, 110), "#edad95"),
            ("face_base", "ellipse", (32, 24, 104, 102), "#edad95"),
            ("mouth", "ellipse", (58, 80, 77, 85), "#8e4858"),
            ("hair_front", "polygon", [(26, 66), (30, 36), (46, 22), (80, 15), (103, 27),
                                        (106, 62), (88, 52), (72, 37), (51, 51), (41, 48)], "#3a3b54"),
        ]
    for side, (x0, y0, x1, y1) in (("l", left), ("r", right)):
        middle = (x0 + x1) // 2
        shapes.extend([
            (f"eye_white_{side}", "ellipse", (x0, y0, x1, y1), "#fff4e6"),
            (f"pupil_{side}", "ellipse", (middle - 3, y0 + 1, middle + 3, y1 - 1), "#29455a"),
            (f"eye_{side}", "line", [(x0, y0 + 3), (middle - 4, y0), (middle + 4, y0), (x1, y0 + 3)], "#231d3d"),
        ])

    graph = {"kind": "CharacterGraph", "schemaVersion": 1, "id": "control" if control else "portrait",
             "canvas": {"width": width, "height": height}, "regions": []}
    layers, assets = [], {}

    def bind(ident, image):
        stream = BytesIO()
        image.save(stream, format="PNG")
        assets[ident] = stream.getvalue()
        return {"assetId": ident, "sha256": sha256(assets[ident]).hexdigest()}

    for role, method, points, color in shapes:
        image = Image.new("RGBA", (width, height))
        painter = ImageDraw.Draw(image)
        options = {"width": 2} if method == "line" else {}
        getattr(painter, method)(points, fill=color, **options)
        if role == "torso":
            painter.rectangle((18, 123, 23, 128), fill="#1dff23")
        x0, y0, x1, y1 = image.getbbox()
        image = image.crop((x0, y0, x1, y1))
        graph["regions"].append({"id": role, "role": role, "confidence": 1})
        layer = {"kind": "LayerAsset", "schemaVersion": 1, "id": role,
                 "regionId": role, "rgba": bind(role, image),
                 "bounds": {"x": x0, "y": y0, "width": image.width, "height": image.height},
                 "provenance": {"origin": "source_visible", "confidence": 1}}
        if role == "torso":
            mask = Image.new("L", image.size, 255)
            ImageDraw.Draw(mask).rectangle((18 - x0, 123 - y0, 23 - x0, 128 - y0), fill=0)
            layer["mask"] = bind("torso-mask", mask)
        layers.append(layer)
    return graph, layers, assets


def generate(control):
    if not UPSTREAM.is_dir():
        raise RuntimeError(f"the pinned image2live2d source is needed for this integration test: {UPSTREAM}")
    path = str(UPSTREAM)
    if path not in sys.path:
        sys.path.insert(0, path)
    graph, layers, assets = fixture(control)
    before = copy.deepcopy((graph, layers, assets))
    result = build_layer_rig(graph, layers, assets, revision_id="trial-1")
    if (graph, layers, assets) != before:
        raise AssertionError("generation mutated its input")
    return result


def role_meshes(result):
    roles = {region["id"]: region["role"] for region in result.graph["regions"]}
    layers = {layer["id"]: roles[layer["regionId"]] for layer in result.rig["layers"]}
    return {layers[mesh["layerId"]]: mesh["id"] for mesh in result.rig["meshes"]}


class LayerRigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = [generate(False), generate(True)]

    def test_head_pitch_bends_exposed_neck_without_dragging_the_lower_attachment(self):
        result = self.results[0]
        neck = role_meshes(result)["neck"]
        rig = result.rig
        neutral = evaluate_pose(rig,{})[neck].vertices
        top = neutral[:,1] <= np.quantile(neutral[:,1],.2)
        base = neutral[:,1] == neutral[:,1].max()
        for value in (-30,30):
            posed = evaluate_pose(rig,{"ParamAngleY":value})[neck].vertices
            self.assertGreater(float(np.max(posed[top,1]-neutral[top,1])),0.)
            np.testing.assert_array_equal(posed[base],neutral[base])
            body = {"ParamBodyAngleY":7.}
            moved = evaluate_pose(rig,body)[neck].vertices
            combined = evaluate_pose(rig,body | {"ParamAngleY":value})[neck].vertices
            self.assertGreater(float(np.max(combined[top,1]-moved[top,1])),0.)
            np.testing.assert_array_equal(combined[base],moved[base])

    def test_far_eye_keyform_keeps_the_eye_parts_on_one_local_warp(self):
        for result in self.results:
            names = role_meshes(result)
            members = {side: [names[f"{part}_{side}"] for part in ("eye_white", "pupil", "eye", "eye_closed")]
                       for side in "lr"}
            original = copy.deepcopy(result.rig)
            face = next(m for m in original["meshes"] if m["id"] == names["face_base"])
            head = next(d for d in original["deformers"] if d["id"] == face["deformerId"])
            children = {d["id"] for d in original["deformers"] if d["parentId"] == head["id"]}
            original["deformers"] = [d for d in original["deformers"] if d["id"] not in children]
            original["deformerKeyforms"] = [key for key in original["deformerKeyforms"] if key["deformerId"] not in children]
            for mesh in original["meshes"]:
                if mesh["deformerId"] in children:
                    mesh["deformerId"] = head["id"]
            # Use a known failure where both eye groups only translate with the head.
            for key in original["deformerKeyforms"]:
                if key["deformerId"] == head["id"] and "ParamAngleX" in key["coordinates"]:
                    shift = key["coordinates"]["ParamAngleX"] / 60 * np.ptp(np.asarray(face["vertices"])[:, 0]) / 2
                    key["positions"] = [[x + shift, y] for x, y in head["grid"]["points"]]
            rig = copy.deepcopy(original)
            project_far_eye(rig, result.graph, result.assets)
            eyes = {m["id"]: m["deformerId"] for m in rig["meshes"] if m["id"] in members["l"] + members["r"]}
            for side in "lr":
                self.assertEqual(len({eyes[ident] for ident in members[side]}), 1)
            self.assertNotEqual(eyes[members["l"][0]], eyes[members["r"][0]])

            neutral = evaluate_pose(original, {})
            ordered = sorted(members, key=lambda side: neutral[members[side][0]].vertices[:, 0].mean())
            for yaw, far, near in ((-30, *ordered), (30, *reversed(ordered))):
                for extra in ({}, HALF_BLINK | {"ParamEyeBallX": .5}):
                    pose = {**extra, "ParamAngleX": yaw}
                    before, after = evaluate_pose(original, pose), evaluate_pose(rig, pose)
                    for ident in members[near]:
                        np.testing.assert_array_equal(after[ident].vertices, before[ident].vertices)
                    for ident in members[far][:2]:
                        self.assertLess(np.ptp(after[ident].vertices[:, 0]), np.ptp(before[ident].vertices[:, 0]))
                        np.testing.assert_array_equal(after[ident].vertices[:, 1], before[ident].vertices[:, 1])
                        self.assertEqual(after[ident].opacity, before[ident].opacity)

    def test_texture_crop_preserves_hidden_rgb_and_edge_coordinates(self):
        image = Image.new("RGBA", (31, 19))
        image.putpixel((8, 3), (170, 15, 99, 0))
        image.putpixel((26, 13), (11, 42, 127, 128))
        points = np.array([[7.5, 6.5], [30.5, 11], [17.25, 16]])
        uvs = points / image.size
        left, top, right, bottom = _texture_box(image, uvs)
        self.assertEqual((left, top, right, bottom), (6, 2, 31, 17))
        cropped = image.crop((left, top, right, bottom))
        restored = Image.new("RGBA", image.size)
        restored.paste(cropped, (left, top))
        self.assertEqual(restored.tobytes(), image.tobytes())
        local = _crop_uvs(uvs, (left, top, *cropped.size, *image.size))
        np.testing.assert_allclose(np.asarray(local) * cropped.size + [left, top], points, rtol=0, atol=1e-12)

    def test_adapter_rasterizes_both_blinks_and_head_warp(self):
        for result in self.results:
            with self.subTest(case=result.rig["id"]):
                rig = result.rig
                meshes = role_meshes(result)
                self.assertTrue(rig["deformerKeyforms"])
                self.assertTrue(rig["physicsGroups"])
                poses = {name: evaluate_pose(rig, state) for name, state in STATES.items()}
                for side in ("l", "r"):
                    for role, expected in ((f"pupil_{side}", [1, 0.5, 0]),
                                           (f"eye_closed_{side}", [0, 0.5, 1])):
                        self.assertEqual([poses[key][meshes[role]].opacity
                                          for key in ("neutral", "half-blink", "closed")], expected)
                        self.assertEqual(poses["combined"][meshes[role]].opacity, expected[-1])
                head = meshes["face_base"]
                self.assertGreater(np.max(np.abs(poses["turn"][head].vertices - poses["neutral"][head].vertices)), 1.0)
                images = {name: np.asarray(render_frame(rig, result.assets, state)) for name, state in STATES.items()}
                self.assertGreater(np.count_nonzero(images["neutral"][:, :, 3]), 1000)
                for name in set(STATES) - {"neutral"}:
                    self.assertGreater(np.count_nonzero(np.any(images["neutral"] != images[name], axis=2)), 10, name)
                self.assertEqual(np.count_nonzero(np.all(images["neutral"][:, :, :3] == [29, 255, 35], axis=2)), 0)
                torso = next(layer for layer in rig["layers"] if layer["regionId"] == "torso")
                bounds = torso["bounds"]
                self.assertEqual(read_layer(torso, result.assets).getpixel((20-bounds["x"], 125-bounds["y"]))[3], 0)

    def test_asset_binding_and_deformer_contract_fail_closed(self):
        graph, layers, assets = fixture(False)
        invalid = assets | {"torso-mask": b"invalid"}
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            build_layer_rig(graph, layers, invalid, revision_id="trial")
        with self.assertRaisesRegex(ValueError, "must match"):
            build_layer_rig(graph, layers, assets | {"unbound": b"unused"}, revision_id="trial")
        rig = copy.deepcopy(self.results[0].rig)
        rig["deformerKeyforms"][0]["positions"].pop()
        with self.assertRaisesRegex(ContractError, "point count"):
            validate(rig)

    def test_outside_crop_is_rejected_for_layers_and_embedded_rigs(self):
        rig = copy.deepcopy(self.results[0].rig)
        layer = next(layer for layer in rig["layers"] if "uncroppedBounds" in layer)
        layer["uncroppedBounds"]["x"] = layer["bounds"]["x"] + 1
        for document in (layer, rig):
            with self.subTest(kind=document["kind"]), self.assertRaisesRegex(ContractError, "inside its uncropped bounds"):
                validate(document)


if __name__ == "__main__":
    unittest.main()
