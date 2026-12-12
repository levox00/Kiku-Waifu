import unittest

import numpy as np
from PIL import Image,ImageDraw

from services.generation.eye_material import refine_eyes
from services.generation.eye_closure import EyeClosure
from services.generation.eye_keyforms import _lid_mesh,_opening_keys
from packages.runtime.pose import MeshPose
from packages.runtime.render import render_layer_mesh


class EyeMaterialTests(unittest.TestCase):
    def test_paired_bridge_uses_other_eye_at_the_reflected_columns_only_for_the_extension(self):
        size = (36,34)
        iris = Image.new("RGBA",size)
        ImageDraw.Draw(iris).ellipse((11,9,25,24),fill="white")
        lash = Image.new("RGBA",size)
        ImageDraw.Draw(lash).arc((5,4,32,20),178,359,fill="#422933",width=3)
        bridge = Image.new("RGBA",size)
        ImageDraw.Draw(bridge).line(((24,6),(29,9)),fill="#422933",width=3)
        donor = EyeClosure(dict(iris=iris,upperLid=lash),(5,5))
        target = EyeClosure(dict(iris=iris,upperLid=lash,extension=bridge),(64,5),upper_extensions=("extension",))
        donor.shift[:] = np.linspace(0,20,size[0])
        columns = np.array([25,27])
        points = np.column_stack((64.5+columns,np.full(2,12.5)))
        source_before = target.lid_vertices("upperLid",points,.5)
        target.bind_paired_lash_bridge(donor,("extension",))
        np.testing.assert_array_equal(target.lid_vertices("upperLid",points,.5),source_before)
        center,_ = target.extension_curves["extension"]
        points[:,1] = 5.5+center[columns]
        np.testing.assert_allclose(target.lid_vertices("extension",points,0),points)
        np.testing.assert_allclose(target.lid_vertices("extension",points,.5)[:,1]-points[:,1],
                                   donor.shift[[11,9]]/2)

    def test_projected_lash_narrows_towards_closed_pose_and_preserves_neutral_mesh(self):
        size = (70,44)
        upper = Image.new("RGBA",size)
        ImageDraw.Draw(upper).arc((19,10,59,32),185,355,fill="#442c36",width=4)
        interior = Image.new("RGBA",size)
        ImageDraw.Draw(interior).ellipse((20,13,57,32),fill="white")
        tail = Image.new("RGBA",size)
        ImageDraw.Draw(tail).line(((14,21),(23,19)),fill="#442c36",width=4)
        tiles = dict(iris=interior,upperLid=upper,extension=tail)
        eye = EyeClosure(tiles,(0,0),traced_aperture=True,upper_extensions=("extension",),project_lash=True)
        points = np.float64([[18.5,19.5],[18.5,22.5],[22.5,19.5]])
        np.testing.assert_allclose(eye.lid_vertices("extension",points,0),points)
        for closure in (.25,.5,.75,1):
            warped = eye.lid_vertices("extension",points,closure)
            self.assertGreater(warped[2,0]-warped[0,0],0)
            self.assertGreater(warped[1,1]-warped[0,1],0)
            self.assertLess(warped[1,1]-warped[0,1],3)
        self.assertLess(np.asarray(eye.pose(1)["extension"].getchannel("A")).sum(),
                        np.asarray(eye.pose(1,project_width=False)["extension"].getchannel("A")).sum())

    def test_partial_lash_keeps_atlas_registration_and_translucent_neutral_fringe(self):
        size = (19,17)
        white = Image.new("RGBA",size)
        ImageDraw.Draw(white).ellipse((3,4,16,12),fill="white")
        white.putpixel((9,3),(211,224,222,22))
        lash = Image.new("RGBA",size)
        ImageDraw.Draw(lash).arc((3,3,16,14),186,273,fill="#493240",width=2)
        eye = EyeClosure(dict(iris=white,upperLid=lash),(54,82),traced_aperture=True)
        np.testing.assert_array_equal(np.array(eye.pose(.000001)["iris"]),np.array(white))
        box = lash.getbbox()
        tile = lash.crop(box)
        layer = {"id":"lid","bounds":{"x":54+box[0],"y":82+box[1],"width":tile.width,"height":tile.height}}
        keys = _opening_keys(eye,["upperLid"])
        mesh,forms = _lid_mesh(eye,"upperLid",layer,keys,"ParamEyeROpen",2)
        self.assertEqual(len(keys),len(forms))
        rest = render_layer_mesh(mesh,MeshPose(np.array(forms[-1]["positions"]),1),tile,eye.origin,size)
        np.testing.assert_array_equal(np.array(rest),np.array(lash))
        self.assertTrue(np.all(np.diff(keys)>0))
        self.assertNotEqual(forms[0]["positions"],forms[-1]["positions"])

    def drawing(self, with_white=False):
        size = (420,280)
        source = Image.new("RGBA",size,"#c79582")
        pen = ImageDraw.Draw(source)
        pen.ellipse((140,115,230,153),fill="#fff6e3")
        pen.ellipse((167,120,204,150),fill="#5460a0")
        pen.ellipse((176,126,194,145),fill="#25243a")
        pen.ellipse((176,126,183,133),fill="white")
        pen.line([(140,133),(151,122),(167,115),(188,113),(207,115),(229,128)],
                 fill="#28232c",width=4)
        pen.ellipse((153,95,164,101),fill="#fff6e3")
        material = [("skin","face",None,None)]
        if with_white:
            material.append(("white","eyewhite-l",None,None))
        material.extend([("iris","irides-l",None,None),("line","eyelash-l",None,None)])
        indices = {k:i for i,(k,*_) in enumerate(material,1)}
        rgb = np.asarray(source)[:,:,:3]
        owners = np.ones(rgb.shape[:2],np.int32)
        for color in ("5460a0","25243a","ffffff","28232c"):
            shade = np.frombuffer(bytes.fromhex(color),dtype=np.uint8)
            owners[np.all(rgb==shade,axis=2)] = indices["line" if color=="28232c" else "iris"]
        if with_white:
            selection = np.all(rgb==[255,246,227],axis=2)
            selection[:110] = False
            owners[selection] = indices["white"]
        return source,owners,material

    def test_connected_white_or_existing_white_keeps_the_correct_reflection_and_skin(self):
        for existing in (False,True):
            image,owners,materials = self.drawing(existing)
            revised,entries,order,groups = refine_eyes(image,owners,materials)
            p = groups["l"]["parts"]
            ids = {i:k for i,(k,*_) in enumerate(entries,1)}
            self.assertEqual(ids[revised[135,151]],p["sclera"])
            self.assertEqual(ids[revised[129,180]],p["highlights"])
            self.assertEqual(ids[revised[138,184]],p["pupil"])
            self.assertEqual(ids[revised[98,159]],"skin")
            self.assertLess(order.index(p["sclera"]),order.index(p["iris"]))
            if existing:
                self.assertEqual(p["sclera"],"white")

    def test_missing_lash_anchor_preserves_original_material(self):
        image,owners,materials = self.drawing()
        owners[owners==3] = 1
        revised,_,_,groups = refine_eyes(image,owners,materials)
        np.testing.assert_array_equal(revised,owners)
        self.assertFalse(groups)

    def textured_pair(self, *, disconnected=False):
        image, old, materials = self.drawing(True)
        # Two same-character eyes with graded ink. The segmenter lists lashes
        # below the whites and omits the visible lash from one ownership mask.
        original = np.asarray(image).copy()
        yy,xx = np.indices(old.shape)
        iris = old==3
        original[iris,1] -= ((yy[iris]+xx[iris])%7).astype(np.uint8)
        rows = [materials[0],("lash-l","eyelash-l",None,None),("lash-r","eyelash-r",None,None),
                ("white-l","eyewhite-l",None,None),("white-r","eyewhite-r",None,None),
                ("iris-l","irides-l",None,None),("iris-r","irides-r",None,None),
                ("hair","front hair",None,None)]
        left = np.choose(old,[0,1,4,6,1])
        right = np.choose(old,[0,1,5,7,3])
        if disconnected:
            original[old==4] = [199,149,130,255]
            original[90:93,160:206] = [40,35,44,255]
            right[old==4] = 1
            right[90:93,160:206] = 3
        # Dark foreground strand over both eyes and well away from the aperture.
        original[102:138,170:173] = [76,45,43,255]
        left[102:138,170:173] = right[102:138,170:173] = 8
        return Image.fromarray(np.concatenate([original,original[:,::-1]],axis=1)),np.hstack([left,right[:,::-1]]),rows

    def test_textured_eyes_trace_missing_lash_without_moving_foreground_ink(self):
        image,owners,materials = self.textured_pair()
        revised,entries,order,groups = refine_eyes(image,owners,materials)
        self.assertEqual(set(groups),{"l","r"})
        for side,group in groups.items():
            parts = group["parts"]
            self.assertEqual(group["basis"],"registered-aperture-and-visible-lash")
            self.assertLess(order.index(parts["sclera"]),order.index(parts["iris"]))
            self.assertLess(order.index(parts["iris"]),order.index(parts["upperLid"]))
            self.assertLess(order.index(parts["upperLid"]),order.index("hair"))
            lid = next(i for i,row in enumerate(entries,1) if row[0]==parts["upperLid"])
            self.assertGreater((revised==lid).sum(),20)
        np.testing.assert_array_equal(revised[owners==8],owners[owners==8])

    def test_disconnected_brow_is_not_a_replacement_lash(self):
        image,owners,materials = self.textured_pair(disconnected=True)
        revised,_,_,groups = refine_eyes(image,owners,materials)
        self.assertFalse(groups)
        np.testing.assert_array_equal(owners,revised)

    def test_closure_clips_reflections_and_keeps_canthus_travel_local(self):
        white = Image.new("RGBA",(110,70))
        ImageDraw.Draw(white).ellipse((8,15,99,54),fill="white")
        lid = Image.new("RGBA",white.size)
        ImageDraw.Draw(lid).arc((8,13,99,55),180,360,fill="black",width=4)
        iris = Image.new("RGBA",white.size)
        ImageDraw.Draw(iris).ellipse((43,17,64,52),fill="blue")
        rig = EyeClosure({"iris":iris,"sclera":white,"upperLid":lid},(99,101))
        count = [np.count_nonzero(rig.pose(v)["iris"].getchannel("A")) for v in (0,.5,1)]
        self.assertGreater(count[0],count[1])
        self.assertGreater(count[1],0)
        self.assertEqual(count[2],0)
        self.assertGreater(rig.shift[55],rig.shift[10]+8)

    def test_partial_upper_rim_spans_visible_aperture_and_both_rims_move(self):
        size = (91,65)
        white = Image.new("RGBA",size)
        ImageDraw.Draw(white).ellipse((12,14,79,51),fill="white")
        iris = Image.new("RGBA",size)
        ImageDraw.Draw(iris).ellipse((32,14,57,51),fill="#31698e")
        upper = Image.new("RGBA",size)
        ImageDraw.Draw(upper).arc((12,11,79,54),192,292,fill="#302426",width=3)
        lower = Image.new("RGBA",size)
        ImageDraw.Draw(lower).arc((12,12,79,52),50,125,fill="#763b39",width=2)
        eye = EyeClosure(dict(iris=iris,sclera=white,upperLid=upper,lowerLid=lower),(10,20),
                         traced_aperture=True)
        mid,closed = eye.pose(.5),eye.pose(1.)
        self.assertLess(mid["lowerLid"].getbbox()[3],lower.getbbox()[3])
        self.assertIsNone(closed["lowerLid"].getbbox())
        self.assertIsNone(closed["sclera"].getbbox())
        self.assertGreater(closed["upperLid"].getbbox()[2],upper.getbbox()[2])
        self.assertLess(closed["upperLid"].getbbox()[3],lower.getbbox()[3])
        source_y = np.where(np.asarray(white.getchannel("A"))[:,45]>0)[0]
        half_y = np.where(np.asarray(mid["sclera"].getchannel("A"))[:,45]>0)[0]
        self.assertLess(source_y[0],half_y[0])
        self.assertLess(half_y[-1],source_y[-1])
