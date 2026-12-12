import json
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from psd_tools import PSDImage

from services.generation.cubism_artwork import write_layers
from services.generation.psd_parts import pixel_layers
from services.inpainting.assemble import assemble


class CubismCompletionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.job,self.result = [self.root / name for name in ("job","result")]
        self.job.mkdir()
        self.result.mkdir()
        size = (24,16)
        source = Image.new("RGBA",size)
        rows = []
        for key,x,color in (("rear",2,"#353535"),("front",12,"#dacafa")):
            tile = Image.new("RGBA",(10,10),color)
            source.paste(tile,(x,3))
            rows.append((key,key,{"x":x,"y":3,"width":10,"height":10},tile))
        source.save(self.root/"source.png")
        input_hash = sha256((self.root/"source.png").read_bytes()).hexdigest()
        info = write_layers(size,rows,self.root/"input.psd")
        info["sourceSha256"] = input_hash
        meta = {"sourceLayers":{"authoringImport":info,"sourceSha256":input_hash}}
        (self.root/"artwork.json").write_text(json.dumps(meta))
        for name,box in (("visible",(2,3,12,13)),("hidden",(12,3,15,13)),("occluder",(12,3,22,13))):
            mask = Image.new("L",size)
            mask.paste(255,box)
            mask.save(self.job/(name+".png"))
        raw = Image.new("RGB",size,"#353535")
        raw.save(self.result/"prediction.png")
        Image.composite(raw.convert("RGBA"),Image.new("RGBA",size),Image.open(self.job/"hidden.png")).save(self.result/"extension.png")
        (self.job/"profile.json").write_text('{"revision":"trial"}')
        (self.job/"placement.json").write_text(json.dumps({"receiver":"rear","movesWith":"rear",
                                                          "coverLayers":["front"],"pixelCount":30}))
        job = {key:key+".png" for key in ("visible","occluder","hidden")}
        job.update(sourceSha256=input_hash,seed=1)
        (self.job/"job.json").write_text(json.dumps(job))
        receipt = {"inputSha256":input_hash,"jobSha256":sha256((self.job/"job.json").read_bytes()).hexdigest(),
                   "outputSha256":sha256((self.result/"prediction.png").read_bytes()).hexdigest(),
                   "profileRevision":"trial","hiddenPixels":30,"seed":1}
        (self.result/"receipt.json").write_text(json.dumps(receipt))

    def build(self):
        return assemble(self.root,[(self.job,self.result)],self.root/"out")

    def test_roundtrip_exposes_local_binding_and_both_psds(self):
        manifest = json.loads(self.build().read_bytes())
        self.assertEqual(manifest["bindings"][0]["movesWith"],"rear")
        self.assertEqual([r["id"] for r in manifest["import"]["layers"]],
                         [manifest["bindings"][0]["id"],"rear","front"])
        material = PSDImage.open(self.root/"out/APEX-Material.psd")
        self.assertTrue(all(layer.mask for _,layer in pixel_layers(material)))
        self.assertTrue(material[0].is_group())
        self.assertEqual([layer.name for layer in material[0]],["rear - concealed","rear"])
        self.assertEqual([path for path,_ in pixel_layers(material)],[("Teil - rear",),("Teil - rear",),()])
        with self.assertRaises(FileExistsError):
            self.build()

    def test_changed_extension_does_not_create_partial_output(self):
        Image.new("RGBA",(24,16),"red").save(self.result/"extension.png")
        with self.assertRaisesRegex(ValueError,"masked prediction"):
            self.build()
        self.assertFalse((self.root/"out").exists())

    def test_changed_conditioning_after_recut_requires_new_completion(self):
        visible = self.job/"visible.png"
        with Image.open(visible) as image:
            mask = image.copy()
        mask.paste(255,(11,0,22,3))
        mask.save(visible)
        with self.assertRaisesRegex(ValueError,"changed source cut"):
            self.build()
        self.assertFalse((self.root/"out").exists())

    def test_only_a_measured_closed_seam_can_seed_an_alternate_cavity(self):
        placement = self.job/"placement.json"
        placement.write_text(json.dumps({**json.loads(placement.read_bytes()),"paletteSource":"front","mouthSeam":"front"}))
        with self.assertRaisesRegex(ValueError,"palette seed"):
            self.build()
        self.assertFalse((self.root/"out").exists())

    def test_new_sampling_seed_keeps_the_same_layer_identity_on_reimport(self):
        first = json.loads(self.build().read_bytes())["import"]["layers"][0]
        job_path = self.job/"job.json"
        receipt_path = self.result/"receipt.json"
        job = json.loads(job_path.read_bytes())
        job["seed"] = 2
        job_path.write_text(json.dumps(job))
        receipt = json.loads(receipt_path.read_bytes())
        receipt.update(seed=2,jobSha256=sha256(job_path.read_bytes()).hexdigest())
        receipt_path.write_text(json.dumps(receipt))
        second = assemble(self.root,[(self.job,self.result)], self.root/"second")
        layer = json.loads(second.read_bytes())["import"]["layers"][0]
        self.assertEqual((layer["id"],layer["name"]), (first["id"],first["name"]))
