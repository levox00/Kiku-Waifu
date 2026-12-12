import errno
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from hashlib import sha256

from PIL import Image

from services.generation.see_through import SeeThrough, _run_provider, import_layers


class SeeThroughOutputTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup((temporary := tempfile.TemporaryDirectory()).cleanup)
        self.root = Path(temporary.name)
        self.manifest = {"frame_size": [40, 50], "parts": {}}
        self.add_layer("eyelash-l", 0.1)
        self.add_layer("face", 0.3)
        self.add_layer("topwear", 0.8)
        self.add_layer("unmapped detail", 0.4)

    def add_layer(self, tag, depth, offset=(7, 9)):
        x, y = offset
        self.manifest["parts"][tag] = {"tag": tag, "depth_median": depth, "xyxy": [x, y, x + 5, y + 6]}
        Image.new("RGBA", (5, 6), "#243245").save(self.root / f"{tag}.png")

    def import_output(self):
        (self.root / "info.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        return import_layers(self.root, job_id="fixture")

    def test_depth_order_roles_and_source_offsets(self):
        result = self.import_output()
        self.assertEqual(list(result.source_tags.values()), ["topwear", "unmapped detail", "face", "eyelash-l"])
        self.assertEqual([region["role"] for region in result.graph["regions"]], ["torso", "other", "face_base", "eye_l"])
        self.assertEqual(result.unmapped_tags, ("unmapped detail",))
        self.assertEqual(result.layers[2]["bounds"], {"x": 7, "y": 9, "width": 5, "height": 6})
        self.assertEqual(result.assets[result.layers[2]["id"]], (self.root / "face.png").read_bytes())

    def test_wrong_crop_or_empty_face_fails(self):
        self.manifest["parts"]["face"]["xyxy"][2] += 1
        with self.assertRaisesRegex(ValueError, "invalid cropped RGBA"):
            self.import_output()
        self.manifest["parts"].pop("face")
        with self.assertRaisesRegex(ValueError, "no usable face"):
            self.import_output()

    def test_untrusted_tag_and_nonfinite_depth_fail(self):
        self.manifest["parts"]["../face"] = dict(self.manifest["parts"]["face"])
        with self.assertRaisesRegex(ValueError, "invalid provider layer tag"):
            self.import_output()
        self.manifest["parts"].pop("../face")
        self.manifest["parts"]["face"]["depth_median"] = float("nan")
        with self.assertRaisesRegex(ValueError, "invalid depth"):
            self.import_output()

    def test_scoped_cache_keys_and_corruption(self):
        self.import_output()
        provider = SeeThrough.__new__(SeeThrough)
        provider.python = provider.checkout = provider.weights = self.root
        provider.bnb_cuda = "130"
        provider.manifest_digest = "a" * 64
        profile = {"python": "fixture"}
        cache = self.root / "cache"
        png = (self.root / "face.png").read_bytes()

        def fake_provider(cmd, checkout, env, log, timeout, attempts):
            output = Path(cmd[cmd.index("--save_dir") + 1]) / "input/optimized"
            output.mkdir()
            for name in ["info.json", *(f"{tag}.png" for tag in self.manifest["parts"])]:
                shutil.copyfile(self.root / name, output / name)
            attempts.append({"number": 1, "exitCode": 0})

        def run(name, image=png, **options):
            dest = self.root / name
            prepared = provider.decompose(image, dest, job_id=name, cache_dir=cache, **options)
            self.assertEqual(prepared.graph["id"], name)
            return json.loads((dest / "provider-result.json").read_text())

        with patch.object(provider, "_runtime_profile", return_value=profile), patch(
                "services.generation.see_through._run_provider", side_effect=fake_provider) as worker:
            cold = run("first")
            warm = run("second")
            self.assertEqual((cold["cache"], warm["cache"], warm["attempts"]), ("miss", "hit", []))
            self.assertEqual(worker.call_count, 1)
            keys = {cold["cacheKey"], run("seed", seed=1)["cacheKey"], run("steps", steps=2)["cacheKey"],
                    run("resolution", resolution=384)["cacheKey"], run("depth", depth_resolution=512)["cacheKey"],
                    run("group-offload", group_offload=True)["cacheKey"], run("bytes", png + b"extra")["cacheKey"]}
            provider.manifest_digest = "b" * 64
            keys.add(run("checkpoint")["cacheKey"])
            profile["python"] = "changed"
            keys.add(run("runtime")["cacheKey"])
            self.assertEqual(len(keys), 9)

            entry = cache / (cold["cacheKey"] + ".zip")
            with ZipFile(entry, "a") as archive:
                archive.writestr("../escaped", b"invalid")
            provider.manifest_digest = "a" * 64
            profile["python"] = "fixture"
            self.assertEqual(run("repair")["cache"], "invalid")
            self.assertEqual(run("verified")["cache"], "hit")
            self.assertFalse((self.root / "escaped").exists())

            with patch.object(ZipFile, "writestr", side_effect=OSError(errno.ENOSPC, "disk full")):
                uncached = run("no-cache-space", seed=9)
            self.assertEqual((uncached["status"], uncached["cacheWriteError"]["errno"]), ("ready", errno.ENOSPC))
            self.assertFalse((cache / (uncached["cacheKey"] + ".zip")).exists())
            self.assertEqual(list(cache.glob("*.tmp")), [])
            self.manifest["parts"].pop("face")
            (self.root / "info.json").write_text(json.dumps(self.manifest))
            with self.assertRaisesRegex(ValueError, "no usable face"):
                run("invalid-provider-output", seed=10)
            failed = json.loads((self.root / "invalid-provider-output/provider-result.json").read_text())
            self.assertEqual(failed["status"], "failed")
            self.assertFalse((cache / (failed["cacheKey"] + ".zip")).exists())

    def test_retry_exhaustion_and_terminal_errors(self):
        busy = OSError(errno.EBUSY, "fixture busy")
        for error, count in [(busy, 2), (PermissionError(errno.EACCES, "denied"), 1),
                             (subprocess.CalledProcessError(1, ["provider"]), 1),
                             (subprocess.TimeoutExpired(["provider"], 1), 1)]:
            with self.subTest(error=type(error).__name__), patch(
                    "services.generation.see_through.subprocess.run", side_effect=error) as launch, patch(
                    "services.generation.see_through.time.sleep") as backoff, (self.root / "log").open("wb") as log:
                attempts = []
                with self.assertRaises(type(error)):
                    _run_provider(["provider"], self.root, {}, log, 1, attempts)
                self.assertEqual((launch.call_count, len(attempts), backoff.call_count), (count, count, count - 1))

    def test_job_budget_profile_and_input_checked_before_dispatch(self):
        from test_schemas import fixture_documents
        job = fixture_documents()["JobConfig"]
        image = (self.root / "face.png").read_bytes()
        job["input"]["primary"]["sha256"] = sha256(image).hexdigest()
        provider = SeeThrough.__new__(SeeThrough)
        with patch.object(provider, "decompose") as local:
            for paid in (False, True):
                job["budget"]["allowPaidCalls"] = paid
                provider.decompose_job(job, image, self.root)
                local.assert_called_with(image, self.root, job_id=job["jobId"], seed=42, cache_dir=None, timeout_s=600)
            job["budget"]["allowPaidCalls"] = "yes"
            with self.assertRaises(ValueError):
                provider.decompose_job(job, image, self.root)
            job["budget"]["allowPaidCalls"] = False
            with self.assertRaisesRegex(ValueError, "digest"):
                provider.decompose_job(job, image + b"different", self.root)
            job["profile"] = "hosted"
            with self.assertRaisesRegex(ValueError, "profile"):
                provider.decompose_job(job, image, self.root)
            self.assertEqual(local.call_count, 2)


if __name__ == "__main__":
    unittest.main()
