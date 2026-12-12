import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from services.generation.cubism_artwork import write_layers
from services.generation.jaw_pose import JawPose, contact_column


class ContactKeyforms(unittest.TestCase):
    def test_upward_reveal_leaves_one_source_pixel_for_texture_filtering(self):
        grids = contact_column(edge=40, face_top=28, neck_bottom=53, backing=3, weight=1)
        face, neck = grids["face"], grids["neck"]
        self.assertLess(face[2][1], 0)
        self.assertGreater(neck[2][2], 0)
        self.assertLessEqual(neck[2][2]-face[2][1], 2)
        self.assertGreater(face[1][1], neck[1][2])
        self.assertEqual(neck[1][-1], 0)
        self.assertEqual(neck[2][-1], 0)
        self.assertEqual(neck[2][1], neck[2][2])
        for rest, down, up in grids.values():
            for displacement in (down, up):
                self.assertTrue(np.all(np.diff(rest+displacement) > 0))

    def test_evidence_boundary_and_single_pixel_backing(self):
        for _,down,up in contact_column(40,28,53,3,0).values():
            self.assertTrue(np.all(down==0) and np.all(up==0))
        grid = contact_column(40,28,53,1,1)["face"]
        self.assertTrue(np.all(grid[2]==0))
        self.assertGreater(grid[1][1], 0)
        with self.assertRaises(ValueError):
            contact_column(40,40,53,3,1)

    def test_subpixel_warp_preserves_opaque_contact_only_with_sampler_overlap(self):
        size = (36,40)
        edge = 19
        for overlap in (0,1):
            with self.subTest(overlap=overlap), TemporaryDirectory() as tmp:
                root = Path(tmp)
                parts = []
                for key, x, y, w, h, color in (
                    ("backing",6,17,24,3+overlap,(120,85,65)),
                    ("neck",6,20,24,12,(120,85,65)),
                    ("face",3,3,30,17,(230,195,170))):
                    box = {"x":x, "y":y, "width":w, "height":h}
                    parts.append((key,key,box,Image.new("RGBA",(w,h),(*color,255))))
                meta = write_layers(size,parts,root/"import.psd")
                manifest = {"import":meta,"sourceSha256":"fixture", "jawContact":{
                    "face":"face","neck":"neck","runs":[{"x":6,"lastFaceY":[edge]*24}]},
                    "bindings":[{"id":"backing","movesWith":"neck","coverLayers":["face"],"jawLiftPx":3}]}
                (root/"assembly.json").write_text(json.dumps(manifest),encoding="utf-8")
                rig = JawPose(root)
                neutral = np.array(rig.frame(0))
                frame = np.array(rig.frame(.5))
                self.assertTrue(np.any(frame!=neutral))
                lost = (neutral[:,:,3]==255) & (frame[:,:,3]<255)
                self.assertEqual(lost.any(), overlap==0)
                self.assertTrue(np.array_equal(neutral,np.array(rig.frame(0))))
