import json
import tempfile
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from packages.runtime.replay import MotionTimeline, capture_replay, replay_frames
from test_schemas import fixture_documents


class MotionReplayTest(unittest.TestCase):
    def setUp(self):
        documents = fixture_documents()
        self.rig = documents["RigIR"]
        self.rig["keyforms"].insert(0, {
            "meshId": "head-mesh", "coordinates": {"head.x": 0},
            "positions": [[0, 0], [32, 0], [0, 32]],
        })
        self.clip = documents["MotionClip"]
        self.clip["durationMs"] = 750
        self.clip["samples"] = [{"timeMs": 400, "inputs": {"look": 1}}, {"timeMs": 700, "inputs": {}}]
        self.bindings = {"look": "head.x"}
        png = BytesIO()
        Image.new("RGBA", (64, 64), (223, 72, 81, 255)).save(png, format="PNG")
        layer = self.rig["layers"][0]
        layer["rgba"]["sha256"] = sha256(png.getvalue()).hexdigest()
        self.assets = {layer["rgba"]["assetId"]: png.getvalue()}

    def test_sparse_tracks_use_default_then_hold_last_key(self):
        motion = MotionTimeline(self.clip, self.rig["parameters"], self.bindings)
        actual = [motion.at(time)["head.x"] for time in (0, 200, 400, 500, 700, 750)]
        self.assertEqual(actual, [0, 0.5, 1, 1, 1, 1])
        self.rig["parameters"].append({"id": "smile", "minimum": 0, "maximum": 1, "default": 0.25})
        self.clip["samples"][1]["inputs"] = {"smile": 1}
        motion = MotionTimeline(self.clip, self.rig["parameters"], self.bindings)
        self.assertEqual(motion.at(350), {"head.x": 0.875, "smile": 0.625})
        with self.assertRaisesRegex(ValueError, "within the clip"):
            motion.at(751)

    def test_capture_time_hash_alpha_and_frame_motion(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "run"
            trace = capture_replay(self.rig, self.assets, self.clip, dest, fps=5, bindings=self.bindings)
            self.assertEqual(trace, json.loads((dest / "trace.json").read_text()))
            self.assertEqual([frame["timeMs"] for frame in trace["frames"]], [0, 200, 400, 600, 750])
            self.assertEqual([frame["applied"]["head.x"] for frame in trace["frames"]], [0, 0.5, 1, 1, 1])
            for frame in trace["frames"]:
                path = dest / frame["file"]
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), frame["sha256"])
                with Image.open(path) as image:
                    self.assertEqual(image.mode, "RGBA")
            self.assertNotEqual(trace["frames"][0]["sha256"], trace["frames"][1]["sha256"])
            self.assertEqual(trace["frames"][-1]["sha256"], trace["frames"][-2]["sha256"])
            with self.assertRaises(FileExistsError):
                capture_replay(self.rig, self.assets, self.clip, dest, fps=5, bindings=self.bindings)
            self.assertEqual(trace, json.loads((dest / "trace.json").read_text()))

    def test_capture_failure_leaves_parent_empty(self):
        original_save = Image.Image.save

        def fail_second(image, path, **options):
            if Path(path).stem == "000001":
                raise OSError("test I/O failure")
            original_save(image, path, **options)

        with tempfile.TemporaryDirectory() as folder, patch.object(Image.Image, "save", new=fail_second):
            with self.assertRaisesRegex(OSError, "test I/O failure"):
                capture_replay(self.rig, self.assets, self.clip, Path(folder) / "run", fps=5, bindings=self.bindings)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_invalid_inputs_and_unsupported_channels_fail_before_first_frame(self):
        def first(**kwargs):
            return next(replay_frames(self.rig, self.assets, self.clip, **kwargs))

        with self.assertRaisesRegex(ValueError, "unbound motion input"):
            first(fps=5)
        with self.assertRaisesRegex(ValueError, "FPS must be"):
            first(fps=0, bindings=self.bindings)
        self.clip["samples"][0]["inputs"]["look"] = 2
        with self.assertRaisesRegex(ValueError, "outside the range"):
            first(fps=5, bindings=self.bindings)
        self.clip["samples"][0]["inputs"]["look"] = 1
        self.clip["samples"][1]["inputs"]["head.x"] = 1
        with self.assertRaisesRegex(ValueError, "multiple motion inputs"):
            first(fps=5, bindings=self.bindings)
        self.clip["samples"][1]["inputs"].clear()
        self.clip["samples"][0]["triggers"] = ["wink"]
        with self.assertRaisesRegex(ValueError, "support triggers"):
            first(fps=5, bindings=self.bindings)
        self.clip["samples"][0].pop("triggers")
        self.clip["initialState"]["physicsEnabled"] = True
        with self.assertRaisesRegex(ValueError, "support physics or warmup"):
            first(fps=5, bindings=self.bindings)

    def test_physics_is_repeatable_across_display_rates_and_moves_mesh_after_stop(self):
        self.rig["parameters"].append({"id": "drive", "minimum": -1, "maximum": 1, "default": 0})
        self.rig["physicsGroups"] = [{
            "id": "cloth", "inputs": {"drive": 1}, "outputs": {"head.x": 1},
            "pendulum": {"model": "spring_pendulum", "length": 1, "mass": 1, "drag": .2,
                         "gravity": [0,-1], "wind": [0,0], "pitchDriverId": None},
        }]
        self.clip["samples"] = [{"timeMs": t, "inputs": {"drive": x}}
                                for t,x in [(0,0),(99,0),(100,-1),(399,-1),(400,0)]]
        self.clip["initialState"]["physicsEnabled"] = True

        def replay(fps):
            return {f.time_ms: (f.rendered.pose.parameters["head.x"], f.rendered.image.tobytes())
                    for f in replay_frames(self.rig, self.assets, self.clip, fps=fps)}

        slow = replay(20)
        fast = replay(40)
        self.assertEqual(slow, {t: fast[t] for t in slow})
        self.assertEqual(slow, replay(20))
        for sample in self.clip["samples"]:
            sample["inputs"]["drive"] *= -1
        reverse = replay(20)
        for t in slow:
            self.assertAlmostEqual(slow[t][0], -reverse[t][0])
        self.assertTrue(any(f[1] != slow[0][1] for t,f in slow.items() if t > 400))
        self.clip["samples"] = [{"timeMs": 0, "inputs": {"drive": 1}}]
        self.clip["initialState"]["warmupMs"] = 100
        self.assertNotEqual(replay(20)[0][0], 0)
        self.clip["initialState"] = {"physicsEnabled": False, "warmupMs": 0}
        self.assertTrue(all(f[0] == 0 for f in replay(20).values()))

    def test_invalid_texture_fails_without_pending_capture(self):
        corrupt = dict.fromkeys(self.assets, b"bad")
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                capture_replay(self.rig, corrupt, self.clip, Path(folder) / "run", fps=5, bindings=self.bindings)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_tiny_angular_input_settles_without_subpixel_jitter(self):
        from packages.runtime.physics import PhysicsStepper
        self.rig["parameters"].append({"id": "tip", "minimum": -1, "maximum": 1, "default": 0})
        self.rig["physicsGroups"] = [{
            "id": "strand", "inputs": {"head.x": 1}, "outputs": {"tip": 1},
            "pendulum": {"model":"pendulum", "length":1, "mass":1, "drag":.2,
                         "gravity":[0,-1], "wind":[0,0], "pitchDriverId":"head.x"},
        }]
        stepper = PhysicsStepper(self.rig)
        for _ in range(60):
            self.assertEqual(stepper.step({"head.x": .001})["tip"], 0.)
        peaks = [stepper.step({"head.x": .7})["tip"] for _ in range(60)]
        self.assertGreater(max(map(abs, peaks)), .01)


if __name__ == "__main__":
    unittest.main()
