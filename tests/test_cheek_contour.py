import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from services.inpainting.cheek_contour import CheekContour, infer_cheek_contour, refine_receivers
from services.inpainting.part_views import load_contour_guide,local_views


def illustration(mirror=False):
    y,x = np.indices((260,300))
    edge = 242-.0033*(y-62)**2
    thickness = 4*np.hypot(1,.0066*(y-62))
    face = (x>30) & (x<=edge) & (y>=32) & (y<=225)
    ear = (y>=71) & (y<139) & (x>edge) & (x<270)
    hair = (y<218) & (y>=65) & (x>=edge-21+np.maximum(0,(y-151)*.8))
    hair &= x<=edge+np.maximum(0,(y-137)*.8)
    field,ink = (228,172,137),(32,46,74)
    image = np.empty((*x.shape,3),np.uint8)
    image[:] = (68,112,98)
    image[ear] = (195,132,110)
    image[face] = ink
    image[face & (x<edge-thickness)] = field
    image[hair] = (99,44,78)
    step = slice(None,None,-1 if mirror else 1)
    return Image.fromarray(image[:,step]),(face & ~hair)[:,step],(ear & ~hair)[:,step],hair[:,step],edge[:,step]


class CheekContourTests(unittest.TestCase):
    def test_leading_rows_require_an_unbroken_matching_attachment(self):
        image,face,ears,cover,_ = illustration()
        intact = infer_cheek_contour(image,face,ears,cover)
        self.assertIn(77,intact.rows)
        missing = ears.copy()
        missing[78] = False
        diverted = cover.copy()
        diverted[76:79] = np.roll(diverted[76:79],-7,axis=1)
        for ear,lock in ((missing,cover),(ears,diverted)):
            with self.subTest(missing=ear is missing):
                result = infer_cheek_contour(image,face,ear,lock)
                self.assertEqual(result.rows[0],79)
                self.assertFalse(np.asarray(result.guide)[:79,:,3].any())

    def test_colored_curved_attachment_and_reflection(self):
        guides = []
        for mirror in (False,True):
            image,face,ears,cover,edge = illustration(mirror)
            contour = infer_cheek_contour(image,face,ears,cover)
            rows,inside,guide = contour.rows,contour.inside,contour.guide
            self.assertTrue(135 in rows and 165 in rows)
            ink = np.asarray(guide)
            self.assertFalse(ink[:,:,3][~cover].any())
            expected = edge[145,0]
            row = inside[np.where(rows==145)[0][0]]
            if mirror:
                row = row[::-1]
                ink = ink[:,::-1]
            self.assertLess(abs(np.flatnonzero(row)[-1]-expected),3)
            self.assertGreater(np.count_nonzero((ink[:,:,2]>ink[:,:,0]) & (ink[:,:,3]==255)),20)
            guides.append(ink)
        np.testing.assert_array_equal(*guides)

    def test_insufficient_ear_or_undrawn_jaw_keeps_existing_result(self):
        image,face,ears,cover,_ = illustration()
        sliver = ears.copy()
        sliver[:126] = False
        self.assertIsNone(infer_cheek_contour(image,face,sliver,cover))
        uniform = Image.new("RGB",image.size,(232,173,149))
        self.assertIsNone(infer_cheek_contour(uniform,face,ears,cover))

    def test_only_confirmed_lateral_receivers_exchange_pixels(self):
        labels = ["ear","front","rear","face","face","rear","ear","shirt","face","ear"]
        keys = [("front","hair clip"),("face","face"),("ear","ears"),("shirt","neck"),("rear","back hair")]
        def row(values):
            return np.array([values],bool)
        parts = []
        for key,tag in keys:
            mask = row([x==key for x in labels])
            support = mask.copy()
            if key=="rear":
                support[0,4]=True
            parts.append((key,tag,support,mask))
        inside = row([1,1,1,0,0,1,1,1,0,1])
        contour = CheekContour(np.array([0]),inside,np.array([0,1,1,1,1,1,1,1,1,0],bool),None)
        refine_receivers(parts,"face",contour)
        out = np.stack([p[3] for p in parts])
        self.assertTrue((out.sum(axis=0)==1).all())
        actual = [keys[i][0] for i in np.argmax(out,axis=0)[0]]
        self.assertEqual(actual,["ear","front","face","face","rear","face","face","shirt","face","ear"])

    def test_guide_hash_and_restricted_conditioning(self):
        image,face,ears,cover,_ = illustration()
        guide = infer_cheek_contour(image,face,ears,cover).guide
        with TemporaryDirectory() as temp:
            path = Path(temp)/"contour-guide.png"
            guide.save(path)
            job = {"contourGuideSha256":sha256(path.read_bytes()).hexdigest()}
            restored = load_contour_guide(job,path.parent,image.size)
            hidden = np.asarray(guide)[:,:,3]>0
            base = local_views(image,face,hidden,cover,flat_fill=True)
            improved = local_views(image,face,hidden,cover,flat_fill=True,contour=restored)
            self.assertEqual(base[0],improved[0])
            self.assertEqual(base[1].tobytes(),improved[1].tobytes())
            self.assertEqual(base[3].tobytes(),improved[3].tobytes())
            self.assertNotEqual(base[2].tobytes(),improved[2].tobytes())
            path.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                load_contour_guide(job,path.parent,image.size)
