"""UI names and icons must not change any project format or require a network request."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from apex import brand
from apex.preview.mask_review import build_review


class DisplayNameTests(unittest.TestCase):
    def test_change_name_without_changing_project_or_viewer_ids(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(brand, "_ROOT", Path(tmp)):
            config = Path(tmp) / "brand.json"
            self.assertEqual(brand.display_name(), "Creator")
            for invalid in ("{}", "[]", "null", '{"name":"   "}', '{"name":"A\\nB"}'):
                config.write_text(invalid, encoding="utf-8")
                self.assertEqual(brand.display_name(), "Creator")
            config.write_text(json.dumps({"name": "  星 ∞  "}), encoding="utf-8")
            self.assertEqual(brand.display_name(), "星 ∞")

    def test_standalone_review_embeds_the_window_icon_and_escapes_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            Image.new("RGBA", (2, 2), "white").save(path / "pixel.png")
            source = {"original": "pixel.png", "groups": [{"name": "one",
                       "layers": [{"name": "layer", "file": "pixel.png"}]}]}
            file = path / "input.json"
            file.write_text(json.dumps(source), encoding="utf-8")
            with patch("apex.preview.mask_review.display_name", return_value="A & B</title>"):
                page = build_review(file, path / "review.html").read_text(encoding="utf-8")
            self.assertIn("<title>A &amp; B&lt;/title&gt; · Maskenvergleich</title>", page)
            self.assertIn("image/png;base64," + base64.b64encode(brand.ICON.read_bytes()).decode(), page)
            self.assertNotIn("<!--PRODUCT_", page)
            self.assertNotIn("<!--REVIEW_DATA-->", page)
            self.assertNotIn(str(path), page)

    def test_display_assets_live_together(self):
        root = Path(__file__).resolve().parents[1]
        viewer = root / "lab/viewer"
        self.assertEqual(brand.display_name(), json.loads((viewer / "brand.json").read_bytes())["name"])
        self.assertEqual(brand.ICON, viewer / "assets/icon.png")
        with Image.open(brand.ICON) as icon:
            self.assertEqual(icon.size, (256, 256))
        with Image.open(brand.ICON.with_suffix(".ico")) as icons:
            self.assertTrue({(16, 16), (32, 32), (256, 256)}.issubset(icons.ico.sizes()))
