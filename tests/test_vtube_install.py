import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packages.exporters.vtube_install import install_cubism


class CubismInstallationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.library = root / "VTS models"
        self.library.mkdir()
        self.model = root / "Büste.model3.json"
        self.refs = {"Moc": "face.moc3", "Textures": ["atlas/01.png"],
                     "Expressions": [{"File": "smile.exp3.json"}],
                     "Motions": {"Talk": [{"File": "talk.motion3.json", "Sound": "sound.wav"}]}}
        (root / "atlas").mkdir()
        for name in ("face.moc3", "atlas/01.png", "smile.exp3.json", "talk.motion3.json", "sound.wav", "private.psd"):
            (root / name).write_bytes(name.encode())
        self.save()

    def save(self):
        self.model.write_text(json.dumps({"Version": 3, "FileReferences": self.refs}), encoding="utf-8")

    def install(self):
        return install_cubism(self.model, self.library)

    def setup_for_clip(self):
        source = self.model.parent / "APEX source"
        source.mkdir()
        motion = {"Version":3, "Curves":[{"Target":"Parameter", "Id":"ParamBraid"}]}
        (source/"braid.motion3.json").write_text(json.dumps(motion))
        config = {"Version":1, "Name":"APEX-original", "ModelID":"original",
                  "FileReferences":{"Model":"original.model3.json"},
                  "ParameterSettings":[{"Input":"FaceAngleX","OutputLive2D":"ParamBraid"}],
                  "Hotkeys":[{"HotkeyID":"a","Action":"TriggerAnimation","File":"braid.motion3.json"},
                             {"HotkeyID":"b","Action":"TriggerAnimation","File":"braid.motion3.json","FadeSecondsAmount":0.3}]}
        setup = source / "APEX-original.vtube.json"
        setup.write_text(json.dumps(config))
        self.refs["DisplayInfo"] = "display.cdi3.json"
        (self.model.parent / self.refs["DisplayInfo"]).write_text(json.dumps({"Parameters":[{"Id":"ParamBraid"}]}))
        self.save()
        return setup

    def test_hotkeys_preserve_authored_fade_and_vts_personalization(self):
        setup = self.setup_for_clip()
        result = install_cubism(self.model,self.library,apex_setup=setup)
        path = Path(result["installed"]) / result["config"]
        config = json.loads(path.read_bytes())
        self.assertEqual(config["FileReferences"]["Model"],self.model.name)
        self.assertEqual(config["ModelID"],result["modelID"])
        self.assertEqual([k["FadeSecondsAmount"] for k in config["Hotkeys"]],[.01,.3])
        self.assertEqual(len({k["HotkeyID"] for k in config["Hotkeys"]}),2)
        self.assertEqual((path.parent/"braid.motion3.json").read_bytes(),(setup.parent/"braid.motion3.json").read_bytes())
        config["Hotkeys"][0]["FadeSecondsAmount"] = .9
        path.write_text(json.dumps(config))
        self.assertEqual(install_cubism(self.model,self.library,apex_setup=setup),result)
        self.assertEqual(json.loads(path.read_bytes()),config)
        source = json.loads(setup.read_bytes())
        source["Hotkeys"][0]["FadeSecondsAmount"] = .7
        setup.write_text(json.dumps(source))
        self.assertNotEqual(install_cubism(self.model,self.library,apex_setup=setup)["modelID"],result["modelID"])

    def test_bound_install_rejects_mismatched_motion_and_resource_collisions(self):
        setup = self.setup_for_clip()
        motion = setup.parent / "braid.motion3.json"
        original = motion.read_bytes()
        data = json.loads(original)
        data["Curves"][0]["Id"] = "Absent"
        motion.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,"Parameters missing"):
            install_cubism(self.model,self.library,apex_setup=setup)
        motion.write_bytes(original)
        self.refs["Motions"]["Extra"] = [{"File":motion.name}]
        (self.model.parent/motion.name).write_text("{}")
        self.save()
        with self.assertRaisesRegex(ValueError,"conflicts"):
            install_cubism(self.model,self.library,apex_setup=setup)
        self.assertEqual(list(self.library.iterdir()),[])

    def test_only_export_references_and_preserve_local_settings(self):
        receipt = self.install()
        destination = Path(receipt["installed"])
        self.assertEqual(len(receipt["files"]), 6)
        self.assertFalse((destination / "private.psd").exists())
        settings = destination / "bust.vtube.json"
        settings.write_bytes(b"personal settings")
        self.assertEqual(self.install(), receipt)
        (self.model.parent / "face.moc3").write_bytes(b"second revision")
        self.assertNotEqual(self.install()["installed"], str(destination))
        self.assertEqual(settings.read_bytes(), b"personal settings")

    def test_conflicting_existing_file_is_preserved(self):
        file = Path(self.install()["installed"]) / "face.moc3"
        file.write_bytes(b"local edit")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.install()
        self.assertEqual(file.read_bytes(), b"local edit")

    def test_invalid_export_never_appears_in_library(self):
        for changes in ({"Motions": []}, {"Motions": {"A": [None]}}, {"Expressions": {}},
                        {"Textures": ["missing.png"]}, {"Textures": ["../01.png"]}):
            with self.subTest(changes=changes):
                original = self.refs
                self.refs = original | changes
                self.save()
                with self.assertRaises(ValueError):
                    self.install()
                self.assertEqual(list(self.library.iterdir()), [])
                self.refs = original

    def test_concurrent_imports_publish_one_complete_revision(self):
        with ThreadPoolExecutor(4) as threads:
            receipts = list(threads.map(lambda _: self.install(), range(8)))
        self.assertTrue(all(r == receipts[0] for r in receipts))
        self.assertEqual(len(list(self.library.iterdir())), 1)
