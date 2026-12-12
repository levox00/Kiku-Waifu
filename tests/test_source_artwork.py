import unittest
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from packages.runtime.registration import SEE_THROUGH_REVISION, raster_registration
from services.generation.source_artwork import bind_fragment_edges, recover_hair_rim, source_cutouts, visible_owners


class SourceArtworkTests(unittest.TestCase):
    def test_sibling_strands_with_the_same_ink_compete_independently(self):
        labels = np.full((13, 30), -1, np.int32)
        labels[4:9, 3:18] = 1
        labels[4:9, 18:25] = 2
        labels[4, 6] = labels[4, 15] = 0
        image = np.zeros((*labels.shape, 4), np.uint8)
        image[labels >= 0] = (95, 55, 39, 255)
        source = Image.fromarray(image)
        fragments = [("a", "Strähne A", {}, None), ("b", "Strähne B", {}, None)]
        parents = {key: {"sourceLayerId": "hair", "selection": "visible-paint-field"}
                   for key, *_ in fragments}
        cuts = list(source_cutouts(source, labels, fragments, {}))
        revised = bind_fragment_edges(source, cuts, parents, {"hair"}, np.diag([.5, .5, 1]))
        unresolved = next((box, tile) for key, _, box, tile in revised if key == "unresolved")
        self.assertEqual((unresolved[0]["x"], unresolved[0]["y"], unresolved[1].size), (15, 4, (1, 1)))

    def test_only_supported_hair_edges_inherit_an_owner(self):
        image = np.zeros((31, 40, 4), dtype=np.uint8)
        ink = (79, 35, 21, 255)
        image[6:24, 5:25] = ink
        image[7:22, 7:22] = (158, 72, 30, 255)
        image[6, 8, 3] = 127
        image[6, 15, :3] = (231, 184, 37)
        image[12:15, 5:7] = 0
        image[13, 4] = ink
        image[17, 15] = 0
        labels = np.where(image[:, :, 3] > 0, 1, -1).astype(np.int32)
        # Outer trim, contrasting ornament, isolated tip, enclosed hole, joint.
        for y, x in ((6, 8), (6, 15), (13, 4), (17, 14), (6, 23)):
            labels[y, x] = 0
        labels[6, 24] = 2
        expected = labels.copy()
        expected[6, 8] = 1
        for mirror in (False, True):
            step = -1 if mirror else 1
            actual = labels[:, ::step].copy()
            source = Image.fromarray(image[:, ::step])
            recover_hair_rim(source, actual, [1], np.diag([.5, .5, 1]))
            np.testing.assert_array_equal(actual, expected[:, ::step])

    def test_editable_masks_keep_original_color_and_partial_coverage(self):
        from psd_tools import PSDImage
        from services.generation.cubism_artwork import write_layers
        source = Image.new("RGBA", (7,5), (21,40,70,255))
        source.putpixel((1,1),(190,150,20,69))
        owners = np.zeros((5,7), np.int32)
        owners[1,1] = owners[3,5] = 1
        materials = [("accent","Accent",{},None)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"editable.psd"
            write_layers(source.size, source_cutouts(source,owners,materials,{}), path, editable_source=source)
            doc = PSDImage.open(path)
            layer = doc[1]
            self.assertEqual(layer.bbox,(1,1,6,4))
            self.assertEqual(layer.topil().getpixel((0,0)),(190,150,20,69))
            self.assertEqual(layer.mask.topil().getpixel((0,0)),255)
            self.assertEqual(layer.topil().getpixel((1,0)),source.getpixel((2,1)))
            self.assertEqual(layer.mask.topil().getpixel((1,0)),0)
            self.assertEqual(doc.composite(force=True).tobytes(),source.tobytes())

    def test_curved_outline_keeps_inner_highlight_and_open_recess(self):
        from PIL import ImageDraw
        size = (64,72)
        source = Image.new("RGBA",size,"white")
        pen = ImageDraw.Draw(source)
        pen.ellipse((9,9,54,60),fill="#ac7682",outline="black",width=2)
        pen.ellipse((31,22,36,29),fill="white")
        pen.rectangle((38,8,43,20),fill="white")
        material = [("part","part",{"x":0,"y":0,"width":64,"height":72},Image.new("RGBA",size,"black"))]
        labels = visible_owners(source,size,material,np.eye(3),separate_backdrop=True)
        self.assertEqual(labels[11,11],-2)  # inside rectangular bounds, outside curved cheek
        self.assertEqual(labels[25,33],1)   # enclosed eye highlight
        self.assertEqual(labels[18,40],1)   # open notch bordered by head on both sides
        self.assertTrue(np.all(labels[np.any(np.asarray(source)[:,:,:3]!=255,axis=2)]==1))

    def test_bad_material_recovers_uniform_padding_and_keeps_enclosed_pixels(self):
        size = (19,17)
        source = Image.new("RGBA",size,"white")
        # A dark rectangle with a white face detail inside.
        source.paste("black",(4,3,15,14))
        source.paste("white",(7,5,12,10))
        solid = Image.new("RGBA",size,"white")
        material = [("part","part",{"x":0,"y":0,"width":19,"height":17},solid)]
        def assigned():
            return visible_owners(source,size,material,np.eye(3),separate_backdrop=True)
        expected = np.full((17,19),-2)
        expected[3:14,4:15] = 1
        np.testing.assert_array_equal(assigned(),expected)
        for mutation in ("narrow","transparent","varied","blank"):
            with self.subTest(mutation=mutation):
                copy = source.copy()
                if mutation=="narrow":
                    source.putpixel((1,7),(0,0,0,255))
                elif mutation=="transparent":
                    source.putpixel((0,0),(255,255,255,0))
                elif mutation=="varied":
                    source.paste("black",(1,0,12,1))
                else:
                    source.paste("white",(0,0,*size))
                self.assertEqual(assigned()[2,2],1)
                source = copy

    def test_inferred_backdrop_preserves_same_color_on_and_inside_material(self):
        size = (13,13)
        source = Image.new("RGBA",size,"white")
        alpha = np.zeros(size,np.uint8)
        alpha[3:10,3:10] = 255
        alpha[5:8,5:8] = 0
        piece = source.copy()
        piece.putalpha(Image.fromarray(alpha))
        material = [("ring","ring",{"x":0,"y":0,"width":13,"height":13},piece)]
        def assign():
            return visible_owners(source,size,material,np.eye(3),separate_backdrop=True)
        labels = assign()
        self.assertEqual(labels[0,0], -2)
        self.assertEqual(labels[4,4], 1)
        self.assertEqual(labels[6,6], 0)
        source.paste("black",(0,0,13,1))
        self.assertFalse(np.any(assign() == -2))
        source.paste("white",(0,0,13,1))
        source.putpixel((1,1),(255,255,255,0))
        self.assertFalse(np.any(assign() == -2))

    def test_pixel_centers_include_odd_padding_and_all_exif_orientations(self):
        source = Image.new("RGBA", (7, 4), (73, 42, 19, 255))
        source.putpixel((1, 0), (12, 118, 7, 47))
        source.putpixel((0, 0), (9, 8, 7, 0))
        methods = [None, Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.ROTATE_180,
                   Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.TRANSPOSE,
                   Image.Transpose.ROTATE_270, Image.Transpose.TRANSVERSE, Image.Transpose.ROTATE_90]
        for code, method in enumerate(methods, 1):
            with self.subTest(orientation=code):
                mark = Image.new("L", source.size)
                mark.putpixel((1, 0), 255)
                oriented = mark.transpose(method) if method is not None else mark
                plane = Image.new("RGBA", (7, 7))
                alpha = Image.new("L", plane.size)
                alpha.paste(oriented, ((7-oriented.width)//2, (7-oriented.height)//2))
                plane.putalpha(alpha)
                material = [("ink", "ink", {"x":0,"y":0,"width":7,"height":7}, plane)]
                registration = raster_registration(source.size, oriented.size, plane.size, code,
                    {"resolution":7,"sourceRevision":SEE_THROUGH_REVISION}, "a"*64)
                matrix = np.matmul(registration["workToRig"],registration["sourceToWork"])
                labels = visible_owners(source, plane.size, material, matrix)
                self.assertEqual(int((labels == 1).sum()), 1)
                self.assertEqual(labels[0,:2].tolist(), [-1, 1])
                parts = list(source_cutouts(source, labels, material, {}))
                cutout = parts[1][3]
                self.assertEqual(cutout.size, (1,1))
                self.assertEqual(cutout.getpixel((0,0)), source.getpixel((1,0)))

    def test_ambiguous_overlap_is_kept_for_review_and_back_layer_cannot_vote_through_front(self):
        back = Image.new("RGBA",(3,1),"white")
        front = back.copy()
        alpha = Image.new("L",front.size)
        alpha.putdata([0,128,255])
        front.putalpha(alpha)
        bounds = {"x":0,"y":0,"width":3,"height":1}
        material = [("a","back",bounds,back),("b","front",bounds,front)]
        labels = visible_owners(back,back.size,material,np.eye(3))
        self.assertEqual(labels.tolist(), [[1,0,2]])
