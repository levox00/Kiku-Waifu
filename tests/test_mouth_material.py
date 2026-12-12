import unittest

import numpy as np
from PIL import Image, ImageDraw

from services.generation.mouth_material import refine_mouth
from services.generation.mouth_opening import lip_positions, mouth_backings


class MouthMaterialTests(unittest.TestCase):
    def painting(self, *, open_mouth=False, detail=False, white_tooth=False):
        image = Image.new("RGBA",(210,175),"#dba896")
        pen = ImageDraw.Draw(image)
        if open_mouth:
            pen.ellipse((63,79,148,104), fill="#481b35")
        else:
            path = [(x, int(84+4*np.cos((x-105)/26))) for x in range(63,149)]
            pen.line(path,fill="#491b32",width=5)
        if white_tooth:
            pen.rectangle((87,86,111,88),fill="#f3ede6")
        pen.line([(88,101),(95,103),(111,104),(121,102)],fill="#a77472",width=3)
        if detail:
            pen.ellipse((112,64,115,67),fill="#5d4448")
        labels = np.ones((image.height,image.width),np.int32)
        labels[70:113,55:156] = 2
        entries = [("skin","face",None,None),("lips","mouth",None,None)]
        return image,labels,entries,["skin","lips"]

    def test_colored_closed_mouth_and_visible_lower_lip(self):
        im,owners,entries,order = self.painting()
        group = refine_mouth(im,owners,entries,order)
        self.assertEqual(set(group["parts"]),{"seam","upperSkin","lowerSkin","upperRim","lowerRim","lowerLipMark"})
        self.assertEqual(set(order),{e[0] for e in entries})
        region,skin = mouth_backings(im.size,group)
        self.assertTrue(skin.any())
        self.assertFalse((region & skin).any())
        self.assertGreater(region.sum(),800)
        self.assertTrue(np.all(owners[region]>=2))
        self.assertEqual(group["cavity"],"unobserved")
        for value in np.linspace(0,1,11):
            x,top = lip_positions(group,value,"upper")
            _,bottom = lip_positions(group,value,"lower")
            self.assertTrue(np.all(np.diff(x)>0))
            self.assertTrue(np.all(top<=bottom))
            self.assertEqual((x[0],x[-1]),(group["panel"][0],group["panel"][2]-1))

    def test_open_or_decorated_mouth_area_preserves_original_ownership(self):
        for flags in ({"open_mouth":True},{"detail":True},{"white_tooth":True}):
            with self.subTest(flags=flags):
                im,owners,entries,order = self.painting(**flags)
                previous = owners.copy()
                self.assertIsNone(refine_mouth(im,owners,entries,order))
                np.testing.assert_array_equal(owners,previous)
                self.assertEqual(len(entries),2)

    def test_a_single_ink_line_has_no_invented_lower_lip_mark(self):
        image,labels,entries,order = self.painting()
        ImageDraw.Draw(image).rectangle((85,97,125,109), fill="#dba896")
        group = refine_mouth(image,labels,entries,order)
        self.assertNotIn("lowerLipMark",group["parts"])
