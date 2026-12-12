"""Reopen an assembled import PSD and composite replacements in its authored order."""
import json
from hashlib import sha256
from pathlib import Path

from PIL import Image
from psd_tools import PSDImage
from services.generation.psd_parts import pixel_layers


class AssembledArtwork:
    def __init__(self, directory):
        directory = Path(directory)
        self.manifest = json.loads((directory / "assembly.json").read_bytes())
        meta = self.manifest["import"]
        path = directory / meta["file"]
        if path.parent != directory or sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("The selected import PSD differs from its manifest")
        doc = PSDImage.open(path)
        self.size = doc.size
        self.layers = {}
        for rec, (folder,layer) in zip(meta["layers"],pixel_layers(doc),strict=True):
            if rec["id"] in self.layers or layer.name != rec["name"] or list(folder)!=rec.get("folderPath",[]):
                raise ValueError("Ambiguous PSD layer identity")
            self.layers[rec["id"]] = (layer.bbox, layer.topil().convert("RGBA"))

    def composite(self, replacements):
        output = Image.new("RGBA", self.size)
        for key, (box, tile) in self.layers.items():
            origin, tile = replacements.get(key, (box[:2], tile))
            output.alpha_composite(tile, origin)
        return output
