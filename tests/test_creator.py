import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from packages.runtime.project import open_project
from services.generation.creator import generate_project, single_image_job


class CreatorJobTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.dest = self.root / "avatar"
        stream = BytesIO()
        Image.new("RGBA", (16, 16), "navy").save(stream, "PNG")
        self.png = stream.getvalue()

    def test_existing_destination_or_unsupported_job_cannot_start(self):
        occupied = self.root / "existing"
        occupied.mkdir()
        with patch("services.generation.creator._local_tools") as tools:
            with self.assertRaises(FileExistsError):
                generate_project(self.png, occupied)
            for change in ({"exportTargets": ["native", "vts"]}, {"capabilities": [{"id": "extra"}]},
                           {"actions": [{"description": "wave"}]}, {"profile": "unavailable"}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    generate_project(self.png, self.dest, job=single_image_job(self.png) | change)
            with self.assertRaisesRegex(ValueError, "digest"):
                generate_project(self.png + b"different", self.dest, job=single_image_job(self.png))
            tools.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [occupied])

    def test_operator_can_retry_failed_destination_without_partial_package(self):
        with patch("services.generation.creator._local_tools", side_effect=RuntimeError("test provider offline")):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    generate_project(self.png, self.dest)
        self.assertFalse(self.dest.exists())
        receipts = list((self.root / ".apex-work/runs").glob("*/result.json"))
        self.assertEqual(len(receipts), 2)
        for path in receipts:
            result = json.loads(path.read_bytes())
            self.assertEqual((result["status"], result["stage"]), ("failed", "decompose"))
            self.assertEqual([s["id"] for s in result["completedStages"]], ["input"])
        self.assertFalse(list(self.root.glob(".apex-build-*")))

    def test_generate_routes_new_and_cubism_jobs_to_artwork_and_preserves_native_jobs(self):
        from apex.__main__ import main
        image = self.root / "source.png"
        image.write_bytes(self.png)
        config = self.root / "job.json"
        for targets in (None, ["cubism_authoring"], ["native"]):
            with self.subTest(targets=targets):
                args = ["apex", "generate", "--image", str(image), "--out", str(self.dest)]
                if targets:
                    config.write_text(json.dumps(single_image_job(self.png) | {"exportTargets": targets}))
                    args.extend(["--config", str(config)])
                with patch("sys.argv", args), patch("apex.__main__.find_spec", return_value=True), \
                        patch("services.generation.cubism_artwork.generate_artwork") as artwork, \
                        patch("services.generation.creator.prepare_job") as native, \
                        patch("services.generation.creator.run_job"), patch("builtins.print"):
                    main()
                self.assertEqual(artwork.call_count, int(targets != ["native"]))
                self.assertEqual(native.call_count, int(targets == ["native"]))

    def test_project_rejects_an_undeclared_stage_or_external_path(self):
        stages = [{"id": s, "version": 1, "status": "complete", "dependsOn": {}, "outputs": {}}
                  for s in ("input", "decompose", "rig", "preview")]
        manifest = {"schemaVersion": 1, "kind": "NativeProject", "target": "native", "stages": stages}
        file = self.root / "avatar.apex"
        stages[0]["outputs"] = {"../outside.png": "00", "job.json": "00", "source.png": "00"}
        file.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "artifact path"):
            open_project(file)
        stages.pop()
        file.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "stages"):
            open_project(file)
