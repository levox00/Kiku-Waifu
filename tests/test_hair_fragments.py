import unittest

import numpy as np
from PIL import Image, ImageDraw

from services.generation.hair_fragments import split_visible_hair


class HairFragmentsTests(unittest.TestCase):
    def pieces(self, image, name="back hair"):
        parents = {}
        bounds = {"x":17,"y":31,"width":image.width,"height":image.height}
        result = list(split_visible_hair([("hair",name,bounds,image)],parents))
        canvas = Image.new("RGBA",image.size)
        coverage = np.zeros((image.height,image.width),np.int32)
        for ident,_,box,pixels in result:
            x,y = box["x"]-17,box["y"]-31
            canvas.alpha_composite(pixels,(x,y))
            coverage[y:y+pixels.height,x:x+pixels.width] += np.asarray(pixels.getchannel("A"))>0
        np.testing.assert_array_equal(canvas,image)
        np.testing.assert_array_equal(coverage,np.asarray(image.getchannel("A"))>0)
        return result,parents

    def test_flat_hair_needs_a_drawn_seam_to_split_an_adjacent_color_field(self):
        source = Image.new("RGBA",(120,80),(50,70,100,255))
        source.paste((120,100,140,255),(60,0,120,80))
        self.assertEqual(len(self.pieces(source)[0]),1)
        for x in range(52,68):
            t = (x-52)/15.
            source.paste(tuple(round(a*(1-t)+b*t) for a,b in zip((50,70,100),(120,100,140)))+(255,),
                         (x,0,x+1,80))
        self.assertEqual(len(self.pieces(source)[0]),1)
        source.paste((12,12,12,255),(56,0,64,80))
        source.putpixel((0,0),(50,70,100,99))
        pieces,parents = self.pieces(source)
        self.assertEqual(len(pieces),2)
        self.assertEqual({value["sourceLayerId"] for value in parents.values()},{"hair"})
        self.assertFalse(any("inferredInFrontOf" in value for value in parents.values()))
        self.assertEqual(len(self.pieces(source,"topwear")[0]),1)

    def test_t_junction_keeps_whole_stroke_on_the_front_plane_across_color_and_orientation(self):
        boxes = [(105,35,382,245),(42,102,294,315)]
        for rear_color, front_color in ((32,90),(90,32)):
            image = Image.new("RGBA",(420,350))
            for box, fill in zip(boxes, (rear_color,front_color)):
                ImageDraw.Draw(image).rounded_rectangle(box,radius=20,fill=(fill,)*3,
                                                       outline=(245,)*3,width=5)
            for mirror in (False,True):
                source = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if mirror else image
                parts, parents = self.pieces(source)
                self.assertEqual(len(parts),2)
                rear, front = parts
                self.assertEqual(parents[front[0]]["inferredInFrontOf"],rear[0])
                x = 419-170 if mirror else 170
                pixels = front[3]
                offset = (front[2]["x"]-17,front[2]["y"]-31)
                for y in range(102,107):
                    self.assertEqual(pixels.getpixel((x-offset[0],y-offset[1])),(245,245,245,255))

    def test_sparse_painted_texture_is_retained_and_transparent_holes_stay_empty(self):
        rng = np.random.default_rng(42)
        noise = rng.integers(0,255,(100,110,4),dtype=np.uint8)
        noise[:,:,3] = 255
        noise[34:71,30:54] = 0
        self.assertEqual(len(self.pieces(Image.fromarray(noise))[0]),1)
