import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from services.inpainting.lash_contour import propose


class ConcealedLashTests(unittest.TestCase):
    def test_fill_occluded_break_only_with_two_registered_lash_anchors(self):
        size = (36,34)
        iris = Image.new("RGBA",size)
        ImageDraw.Draw(iris).ellipse((11,9,25,24),fill="#296178")
        lash = Image.new("RGBA",size)
        line = [(x,round(7+.021*(x-18)**2)) for x in range(3,34)]
        ImageDraw.Draw(lash).line(line,fill="#49313a",width=3)
        source = Image.new("RGBA",(114,55),"#e8c1aa")
        donor = SimpleNamespace(tiles={"iris":iris,"upperLid":lash},size=size,origin=(7,8))
        target = SimpleNamespace(tiles={"iris":iris,"upperLid":lash.copy()},size=size,origin=(69,8))
        target.tiles["upperLid"].paste((0,0,0,0),(23,0,29,18))
        hair = Image.new("L",source.size)
        ImageDraw.Draw(hair).rectangle((92,8,97,23),fill=255)
        for eye in (target,donor):
            source.alpha_composite(eye.tiles["upperLid"],eye.origin)
        found = propose(target,donor,hair,source)
        self.assertIsNotNone(found)
        hidden = Image.new("1",hair.size)
        hidden.paste(found["hidden"],found["origin"])
        xs = np.nonzero(np.asarray(hidden))[1]
        self.assertEqual((xs.min(),xs.max()),(92,97))
        self.assertIsNone(propose(target,donor,Image.new("L",hair.size),source))
        donor_gap = lash.copy()
        donor_gap.paste((0,0,0,0),(7,0,13,18))
        donor.tiles["upperLid"] = donor_gap
        self.assertIsNone(propose(target,donor,hair,source))

    def test_translucent_segment_can_show_a_tip_through_its_full_travel(self):
        size = (36,34)
        eye_ink = Image.new("RGBA",size)
        ImageDraw.Draw(eye_ink).line([(2,15),(12,8),(23,8),(33,14)],fill="#49313a",width=4)
        iris = Image.new("RGBA",size)
        ImageDraw.Draw(iris).ellipse((11,9,24,24),fill="#286978")
        eye = lambda x,t: SimpleNamespace(tiles={"upperLid":t,"iris":iris},origin=(x,8),size=size)
        donor = eye(7,eye_ink.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
        target = eye(69,eye_ink.copy())
        canvas = Image.new("RGBA",(114,55),"#ebc4af")
        full = Image.new("RGBA",canvas.size)
        for item in (target,donor):
            full.alpha_composite(item.tiles["upperLid"],item.origin)
        cover = Image.new("L",canvas.size)
        d = ImageDraw.Draw(cover)
        d.rectangle((91,8,105,24),fill=255)
        d.rectangle((98,8,105,54),fill=255)
        target.tiles["upperLid"].paste((0,0,0,0),(22,0,36,26))
        canvas.alpha_composite(full)
        opaque = Image.new("RGBA",canvas.size,"#967769")
        tint = Image.blend(opaque,full,.3).convert("RGB")
        mixed = opaque.copy()
        mixed.paste(tint,mask=full.getchannel("A"))
        for paint,expected in [(mixed,True),(opaque,False)]:
            frame = canvas.copy()
            frame.paste(paint,mask=cover)
            result = propose(target,donor,cover,frame)
            self.assertIsNotNone(result)
            mask = Image.new("1",canvas.size)
            mask.paste(result["hidden"],result["origin"])
            self.assertEqual(bool(np.asarray(mask)[:,98:].any()),expected)

    def test_only_occluded_revealable_end_is_proposed_from_the_same_face(self):
        size = (36, 34)
        iris = Image.new("RGBA", size)
        ImageDraw.Draw(iris).ellipse((11, 9, 25, 24), fill="#296178")
        lash = Image.new("RGBA", size)
        line = [(x, round(7 + .021*(x-18)**2)) for x in range(3, 34)]
        ImageDraw.Draw(lash).line(line, fill="#49313a", width=3)
        drawn = Image.new("RGBA", (114, 55), "#e8c1aa")
        donor = SimpleNamespace(tiles={"iris":iris,"upperLid":lash},size=size,origin=(7,8))
        target = SimpleNamespace(tiles={"iris":iris,"upperLid":lash.copy()},size=size,origin=(69,8))
        hair = Image.new("L", drawn.size)
        ImageDraw.Draw(hair).rectangle((92,8,105,24),fill=255)
        for eye in (target,donor):
            drawn.alpha_composite(eye.tiles["upperLid"],eye.origin)
        target.tiles["upperLid"].paste((0,0,0,0),(23,0,36,17))
        q = propose(target,donor,hair,drawn)
        self.assertIsNotNone(q)
        selected = Image.new("1",hair.size)
        selected.paste(q["hidden"],q["origin"])
        self.assertGreater(q["pixels"],8)
        self.assertTrue(np.all(np.asarray(hair)[np.asarray(selected)]==255))
        self.assertIsNone(propose(donor,target,hair,drawn))
        self.assertIsNone(propose(target,donor,Image.new("L",drawn.size),drawn))
        def mirrored(eye):
            return SimpleNamespace(tiles={k:t.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for k,t in eye.tiles.items()},
                                   size=eye.size,origin=(drawn.width-eye.origin[0]-eye.size[0],eye.origin[1]))
        flip = Image.Transpose.FLIP_LEFT_RIGHT
        other_side = propose(mirrored(target),mirrored(donor),hair.transpose(flip),drawn.transpose(flip))
        other = Image.new("1",hair.size)
        other.paste(other_side["hidden"],other_side["origin"])
        np.testing.assert_array_equal(np.asarray(other.transpose(flip)),np.asarray(selected))
        ImageDraw.Draw(hair).rectangle((92,24,105,54),fill=255)
        self.assertIsNone(propose(target,donor,hair,drawn))
