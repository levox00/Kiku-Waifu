import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from services.generation.faint_mouth import add_faint_mouth


class FaintMouthTest(unittest.TestCase):
    def test_only_coherent_stroke_builds_one_hidden_surface(self):
        from services.generation.creator import RESEARCH
        upstream = RESEARCH / "upstream/image2live2d/src"
        sys.path.insert(0, str(upstream))
        self.addCleanup(sys.path.remove, str(upstream))
        from image2live2d.core.types import Layer, LayerStack
        from image2live2d.irr.schema import SemanticRole

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            face = Layer("face", SemanticRole.face_base, root / "face.png", 0, 40, 40)
            lip = Layer("lip", SemanticRole.mouth, root / "lip.png", 1, 40, 40)
            Image.new("RGBA", (40, 40), "#efb393").save(face.texture_path)
            stack = LayerStack([face, lip], 40, 40)
            strokes = Image.new("RGBA", (40, 40))
            draw = ImageDraw.Draw(strokes)
            for x in (11, 16, 21, 26):
                draw.point((x, 25), fill=(120, 45, 50, 50))
            draw.point((26, 25), fill=(120, 45, 50, 70))
            strokes.save(lip.texture_path)
            self.assertIsNone(add_faint_mouth(stack))
            draw.line([(11, 25), (16, 26), (21, 26), (25, 25)], fill=(120, 45, 50, 50))
            strokes.save(lip.texture_path)
            before = lip.texture_path.read_bytes()
            ident = add_faint_mouth(stack)
            self.assertIsNotNone(ident)
            self.assertEqual([layer.id for layer in stack.layers], ["face", ident, "lip"])
            self.assertIsNone(add_faint_mouth(stack))
            self.assertEqual(lip.texture_path.read_bytes(), before)
