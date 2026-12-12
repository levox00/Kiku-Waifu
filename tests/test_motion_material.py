import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from services.inpainting.motion_material import LocalFlux, OUTPUTS, complete_request, plan_surfaces


class FixtureEngine:
    runtime_key = "fixture"

    def __init__(self):
        self.calls = 0

    def run(self, request, result):
        self.calls += 1
        result.mkdir()
        for name in OUTPUTS:
            (result/name).write_bytes((request/"hidden.png").read_bytes() + name.encode())


class MotionMaterialTests(unittest.TestCase):
    def test_retry_mask_change_and_damaged_cache(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            req = root/"request"
            req.mkdir()
            (req/"job.json").write_text("{}")
            (req/"hidden.png").write_bytes(b"first selection")
            cache = root/"cache"
            engine = FixtureEngine()
            self.assertEqual(complete_request(engine,req,root/"first",cache),"generated")
            self.assertEqual(complete_request(engine,req,root/"retry",cache),"reused")
            for name in OUTPUTS:
                self.assertEqual((root/"first"/name).read_bytes(),(root/"retry"/name).read_bytes())
            next(cache.glob("*.zip")).write_bytes(b"interrupted copy")
            self.assertEqual(complete_request(engine,req,root/"repair",cache),"generated")
            (req/"hidden.png").write_bytes(b"another selection")
            self.assertEqual(complete_request(engine,req,root/"revised",cache),"generated")
            self.assertEqual(engine.calls,3)
            self.assertEqual(len(list(cache.glob("*.zip"))),2)

    def test_empty_groups_declared_without_synthetic_requests(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"artwork.json").write_text(json.dumps({"sourceLayers":{"authoringImport":{
                "layers":[],"fragmentParents":{}}}}))
            (root/"decomposition").mkdir()
            (root/"decomposition/layers.json").write_text('{"tags":{}}')
            tasks, report = plan_surfaces(root,root/"requests",42)
            self.assertEqual(tasks,[])
            self.assertEqual(report["missing"],["blink-l","blink-r","mouth","jaw-lift","hair-swing"])

    def test_missing_local_weights_identify_the_file(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ,{"APEX_MODEL_DIR":tmp}):
            with self.assertRaises(FileNotFoundError) as error:
                LocalFlux()
            self.assertIn(tmp,str(error.exception))
            self.assertIn("flux3-image-klein-int8",str(error.exception))
