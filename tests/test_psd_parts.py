import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from psd_tools import PSDImage

from services.generation.cubism_artwork import write_layers
from services.generation.psd_parts import part_folders, pixel_layers


class CubismFolderTests(unittest.TestCase):
    def test_fragment_followers_and_interrupted_draw_order(self):
        order = ["root","under","lock","pin","tip","eye","ornament","other-eye","lid","mouth"]
        rows = [(k,k,{"x":0,"y":0,"width":2,"height":3},Image.new("RGBA",(2,3),(30,70,90,120))) for k in order]
        meta = {"layers":[{"id":k,"name":k} for k in order],"fragmentParents":{
            k:{"selection":"visible-paint-field" if k!="root" else "residual","sourceLayerId":"root"}
            for k in ("root","lock","tip")},
            "eyeGroups":{"l":{"parts":{"iris":"eye","highlights":"other-eye","upperLid":"lid"}}},
            "mouthGroup":{"parts":{"seam":"mouth"}}}
        source = {"layers":[{"id":"root","name":"side hair"}],"authoringImport":meta}
        routes = part_folders(rows,source,[{"id":"under","movesWith":"lock","coverLayers":["eye"]}])
        self.assertEqual(routes["under"],routes["lock"])
        self.assertNotEqual(routes["lock"][0],routes["tip"][0])
        self.assertNotEqual(routes["eye"],routes["other-eye"])
        self.assertNotEqual(routes["eye"],routes["lid"])
        self.assertEqual(routes["pin"],())
        with TemporaryDirectory() as temp:
            path = Path(temp)/"input.psd"
            write_layers((2,3),rows,path,folder_paths=routes)
            actual = list(pixel_layers(PSDImage.open(path)))
            self.assertEqual([(group,leaf.name) for group,leaf in actual],[(routes[k],k) for k in order])

    def test_leaf_names_and_case_collisions_remain_distinguishable(self):
        keys = ["first","second","foreign"]
        names = ["Pony","PONY","Teil - Pony"]
        rows = list(zip(keys,names,[None]*3,[None]*3))
        meta = {"layers":[{"id":key,"name":name} for key,name,_,_ in rows],
                "fragmentParents":{k:{"selection":"visible-paint-field","sourceLayerId":"shared"} for k in keys[:2]}}
        routes = part_folders(rows,{"authoringImport":meta},[])
        folders = [routes[k][-1].casefold() for k in keys[:2]]
        self.assertEqual(len(set(folders)),2)
        self.assertNotIn(names[2].casefold(),folders)
