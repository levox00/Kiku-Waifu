import unittest

from packages.exporters.cubism_exchange import motion3


class CubismMotionExportTest(unittest.TestCase):
    def setUp(self):
        self.parameters = [{"id": "ParamA", "minimum": -1, "maximum": 1, "default": 0.25}]
        self.clip = {"kind": "MotionClip", "schemaVersion": 1, "id": "own", "seed": 0,
                     "durationMs": 900, "initialState": {"physicsEnabled": False, "warmupMs": 0},
                     "samples": [{"timeMs": 250, "inputs": {"ParamA": -1}}, {"timeMs": 700, "inputs": {}}]}

    def test_sparse_curve_uses_rig_default_and_holds_last_value(self):
        motion = motion3(self.clip, self.parameters)
        self.assertEqual(motion["Curves"], [{"Id": "ParamA", "Target": "Parameter",
                                             "Segments": [0, 0.25, 0, 0.25, -1, 0, 0.9, -1]}])
        self.assertEqual(motion["Meta"]["TotalSegmentCount"], 2)
        self.assertEqual(motion["Meta"]["TotalPointCount"], 3)

    def test_unsupported_motion_cannot_silently_disappear(self):
        with self.assertRaisesRegex(ValueError, "unbound"):
            motion3(self.clip, [])
        self.clip["samples"] = [{"timeMs": 250, "inputs": {}}]
        with self.assertRaisesRegex(ValueError, "requires parameter curves"):
            motion3(self.clip, self.parameters)
        self.clip["initialState"]["physicsEnabled"] = True
        with self.assertRaisesRegex(ValueError, "physics"):
            motion3(self.clip, self.parameters)
