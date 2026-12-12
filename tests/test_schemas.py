import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

from packages.schemas import CONTRACT_KINDS, SCHEMA_PATH, ContractError, load_contract, validate


ROOT = Path(__file__).resolve().parents[1]


def fixture_documents():
    primary = {"assetId": "synthetic-avatar-rgba", "sha256": "a" * 64}
    canvas = {"width": 64, "height": 64}
    layer = {
        "kind": "LayerAsset", "schemaVersion": 1, "id": "face-layer", "regionId": "face",
        "rgba": primary, "bounds": {"x": 0, "y": 0, **canvas},
        "provenance": {"origin": "source_visible", "confidence": 1},
    }
    return {
        "JobConfig": {
            "kind": "JobConfig", "schemaVersion": 1, "jobId": "fixture-job", "profile": "default",
            "baselineRig": "required", "imageMode": "single", "input": {"primary": primary, "references": []},
            "seed": 42, "capabilities": [{"id": "head-turn", "controls": {"strength": 0.5}}],
            "exportTargets": ["native", "vts"], "budget": {"allowPaidCalls": False},
        },
        "CharacterGraph": {
            "kind": "CharacterGraph", "schemaVersion": 1, "id": "fixture-character", "canvas": canvas,
            "regions": [
                {"id": "head", "role": "head", "confidence": 1},
                {"id": "face", "role": "face", "parentId": "head", "confidence": 0.8, "landmarks": {"chin": [32, 60]}},
            ],
        },
        "LayerAsset": layer,
        "RigIR": {
            "kind": "RigIR", "schemaVersion": 1, "id": "fixture-rig", "revisionId": "rev-1", "canvas": canvas,
            "layers": [layer], "parameters": [{"id": "head.x", "minimum": -1, "maximum": 1, "default": 0}],
            "deformers": [{"id": "head-deformer", "type": "rotation", "pivot": [16, 16]}],
            "meshes": [{
                "id": "head-mesh", "layerId": layer["id"], "deformerId": "head-deformer",
                "vertices": [[0, 0], [32, 0], [0, 32]], "uvs": [[0, 0], [1, 0], [0, 1]],
                "triangles": [[0, 1, 2]], "drawOrder": 0,
            }],
            "keyforms": [{"meshId": "head-mesh", "coordinates": {"head.x": 1}, "positions": [[8, 0], [39, 3], [4, 33]]}],
        },
        "MotionClip": {
            "kind": "MotionClip", "schemaVersion": 1, "id": "head-sweep", "seed": 42, "durationMs": 800,
            "initialState": {"physicsEnabled": False, "warmupMs": 0},
            "samples": [{"timeMs": 0, "inputs": {"head.x": 0}}, {"timeMs": 800, "inputs": {"head.x": 1}}],
        },
        "CapabilitySpec": {
            "kind": "CapabilitySpec", "schemaVersion": 1, "id": "head-turn", "category": "head",
            "name": "Head turn", "description": "Controls horizontal head rotation.", "status": "experimental", "standard": True,
            "requiredRegions": ["head", "face"], "dependencies": [], "conflicts": [],
            "controls": [{"id": "strength", "minimum": 0, "maximum": 1, "default": 0.5, "unit": "fraction"}],
            "recipeId": "head-warp", "runtimeBindings": ["head.x"],
            "preview": {"componentId": "pose-control", "clipId": "head-sweep", "accuracy": "rig"},
            "exportSupport": {"native": "untested", "vts": "untested"}, "validationCases": ["head-sweep-fixture"],
        },
    }


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.docs = fixture_documents()

    def test_self_contained_wire_schema_and_six_contracts(self):
        wire = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
        self.assertEqual(set(CONTRACT_KINDS), set(self.docs))
        for kind, document in self.docs.items():
            with self.subTest(kind=kind):
                serialized = json.loads(json.dumps(document))
                self.assertEqual([], list(wire.iter_errors(serialized)))
                self.assertIs(serialized, validate(serialized, expected_kind=kind))

    def test_wrong_kind_and_unknown_version_fail_closed(self):
        with self.assertRaisesRegex(ContractError, r"#/kind: expected RigIR"):
            validate(self.docs["JobConfig"], expected_kind="RigIR")
        self.docs["RigIR"]["schemaVersion"] = 2
        with self.assertRaisesRegex(ContractError, r"#/schemaVersion:"):
            validate(self.docs["RigIR"])

    def test_single_image_and_product_input_allowlist(self):
        job = self.docs["JobConfig"]
        job["input"]["references"].append({"assetId": "back-view", "sha256": "b" * 64})
        with self.assertRaisesRegex(ContractError, r"#/input/references:"):
            validate(job)
        job["imageMode"] = "multi"
        validate(job)
        job["input"]["primary"]["sourceModelPath"] = "lab/teacher/source.cmo3"
        with self.assertRaisesRegex(ContractError, r"#/input/primary:.*sourceModelPath"):
            validate(job)

    def test_invalid_asset_digest(self):
        self.docs["LayerAsset"]["rgba"]["sha256"] = "not-a-sha256"
        with self.assertRaisesRegex(ContractError, r"#/rgba/sha256:"):
            validate(self.docs["LayerAsset"])

    def test_graph_cycle_and_missing_parent(self):
        graph = self.docs["CharacterGraph"]
        graph["regions"][0]["parentId"] = "unknown"
        with self.assertRaisesRegex(ContractError, r"#/regions/0/parentId:"):
            validate(graph)
        graph["regions"][0]["parentId"] = "face"
        with self.assertRaisesRegex(ContractError, r"#/regions: cycle"):
            validate(graph)

    def test_missing_rig_link_and_out_of_range_key(self):
        rig = self.docs["RigIR"]
        rig["meshes"][0]["layerId"] = "unknown"
        with self.assertRaisesRegex(ContractError, r"#/meshes/0/layerId:"):
            validate(rig)
        rig["meshes"][0]["layerId"] = "face-layer"
        rig["keyforms"][0]["coordinates"]["head.x"] = 5
        with self.assertRaisesRegex(ContractError, r"#/keyforms/0/coordinates/head\.x:"):
            validate(rig)

    def test_bad_indices_degeneracy_and_flip(self):
        for update, error in (
            ("indices", r"#/meshes/0/triangles/0:.*existing vertices"),
            ("degenerate", r"#/meshes/0/triangles/0:.*zero area"),
            ("inverted", r"#/keyforms/0/positions:.*inverts triangle"),
        ):
            with self.subTest(update=update):
                rig = deepcopy(self.docs["RigIR"])
                if update == "indices":
                    rig["meshes"][0]["triangles"][0][2] = 3
                elif update == "degenerate":
                    rig["meshes"][0]["vertices"][2] = [16, 0]
                else:
                    rig["keyforms"][0]["positions"][2] = [1, -32]
                with self.assertRaisesRegex(ContractError, error):
                    validate(rig)

    def test_json_integral_numbers_are_valid_triangle_indices(self):
        self.docs["RigIR"]["meshes"][0]["triangles"] = [[0.0, 1.0, 2.0]]
        validate(self.docs["RigIR"])

    def test_non_finite_data_and_non_string_keys(self):
        clip = self.docs["MotionClip"]
        for bad in (float("nan"), float("inf")):
            clip["samples"][0]["inputs"]["head.x"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, r"#/samples/0/inputs/head\.x: expected a finite number"):
                validate(clip)
        clip["samples"][0]["inputs"] = {0: 1}
        with self.assertRaisesRegex(ContractError, r"#/samples/0/inputs: JSON object keys must be strings"):
            validate(clip)

    def test_invalid_motion_times(self):
        clip = self.docs["MotionClip"]
        for time in (0, 801):
            clip["samples"][1]["timeMs"] = time
            with self.subTest(time=time), self.assertRaisesRegex(ContractError, r"#/samples/1/timeMs:"):
                validate(clip)

    def test_capability_cannot_claim_validation_with_abstract_preview(self):
        spec = self.docs["CapabilitySpec"]
        spec["status"] = "validated"
        spec["preview"]["accuracy"] = "abstract"
        with self.assertRaisesRegex(ContractError, r"#/preview/accuracy:"):
            validate(spec)

    def test_duplicate_keys_are_rejected_on_disk(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "invalid.json")
            path.write_text('{"kind":"RigIR","kind":"JobConfig"}', encoding="utf-8")
            with self.assertRaisesRegex(ContractError, r"duplicate JSON object key 'kind'"):
                load_contract(path)

    def test_cli_valid_and_invalid_files(self):
        with tempfile.TemporaryDirectory(prefix="apex contract ") as temp:
            path = Path(temp, "synthetic rig.json")
            path.write_text(json.dumps(self.docs["RigIR"]), encoding="utf-8")
            command = [sys.executable, "-B", "-m", "packages.schemas", str(path), "--kind", "RigIR"]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("RigIR", json.loads(result.stdout)["kind"])
            self.docs["RigIR"]["meshes"][0]["triangles"] = [[0, 1, 5]]
            path.write_text(json.dumps(self.docs["RigIR"]), encoding="utf-8")
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(1, result.returncode, result.stderr)
            self.assertIn("#/meshes/0/triangles/0", result.stderr)


if __name__ == "__main__":
    unittest.main()
