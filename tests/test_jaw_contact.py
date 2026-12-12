import unittest

import numpy as np
from PIL import Image

from services.generation.jaw_contact import jaw_exposure, refine_jaw_contact


class JawContactTest(unittest.TestCase):
    entries = [("collar","topwear"),("skin","neck"),("head","face"),("strand","front hair")]

    def drawing(self):
        labels = np.zeros((90,128),np.int32)
        rgba = np.zeros((90,128,4),np.uint8)
        labels[8:45,9:119] = 3
        rgba[8:45,9:119] = (244,221,207,255)
        truth = {}
        for x in range(25,103):
            edge = 41 + int(5*(1-abs(x-64)/40))
            truth[x] = edge
            labels[32:edge-1,x] = 3
            labels[edge-1,x] = 0
            labels[edge:71,x] = 2
            rgba[32:edge,x] = (244,221,207,255)
            rgba[edge-1:edge+1,x] = (70,47,50,255)
            rgba[edge+1:edge+6,x] = (163,124,111,255)
            rgba[edge+6:71,x] = (193,157,144,255)
        labels[71:83,:] = 1
        rgba[71:83,:] = (41,51,83,255)
        # A foreground strand occludes both the jaw and neck and interrupts the trace.
        labels[32:60,57:62] = 4
        rgba[32:60,57:62] = (124,72,86,255)
        return Image.fromarray(rgba),labels,truth

    def test_source_outline_follows_head_and_cast_shadow_stays_on_neck(self):
        source, labels, truth = self.drawing()
        original = labels.copy()
        group = refine_jaw_contact(source,labels,self.entries)
        observed = {r["x"]+i:y for r in group["runs"] for i,y in enumerate(r["lastFaceY"])}
        self.assertEqual(observed,{x:y for x,y in truth.items() if not 57<=x<62})
        for x, y in observed.items():
            self.assertEqual(labels[y,x],3)
            self.assertEqual(labels[y+1,x],2)
        np.testing.assert_array_equal(labels[original==4],original[original==4])
        np.testing.assert_array_equal(labels[original==1],original[original==1])
        hidden = jaw_exposure(group,(labels==3).astype("uint8")*255,(labels==2).astype("uint8")*255,4)
        expected = np.zeros_like(hidden)
        for x,y in observed.items():
            expected[y-3:y+1,x] = True
        np.testing.assert_array_equal(hidden,expected)

    def test_no_contact_without_neck_or_ink(self):
        source, labels, _ = self.drawing()
        missing = labels.copy()
        missing[missing==2] = 0
        self.assertIsNone(refine_jaw_contact(source,missing,self.entries))
        uniform = Image.new("RGBA",source.size,(214,188,171,255))
        self.assertIsNone(refine_jaw_contact(uniform,labels,self.entries))

    def test_disconnected_skin_mark_does_not_create_a_neck_attachment(self):
        source, labels, _ = self.drawing()
        labels[14:19,34:36] = 2
        labels[30:57,80:82] = 0
        group = refine_jaw_contact(source,labels,self.entries)
        for run in group["runs"]:
            for i,y in enumerate(run["lastFaceY"]):
                self.assertGreater(y,35)
                self.assertNotIn(run["x"]+i,(80,81))
