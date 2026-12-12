"""Recover a missing body-bound garment from an independent visible-part segmentation."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO

import numpy as np
from PIL import Image
from scipy import ndimage

from services.generation import garment_parser
from services.generation.see_through import PreparedLayers


def garment_region(classes, alpha):
    """Assign a garment to the torso only if a connected visible region meets the neck."""
    solid = alpha >= 128
    neck = (classes == 3) & solid
    face = (classes == 4) & solid
    if not neck.any() or not face.any():
        return None
    fy, fx = np.nonzero(face)
    face_height = int(fy.max() - fy.min() + 1)
    neck_band = ndimage.binary_dilation(neck, iterations=max(1, round(0.025 * face_height)))
    # A lower-garment prediction in a bust image can identify the visible material
    # without determining its clothing subtype. Require the same neck contact.
    for code, name in ((1, "topwear"), (2, "bottomwear")):
        components, count = ndimage.label(classes == code)
        ids = np.unique(components[neck_band & solid])
        ids = ids[ids != 0]
        if count == 0 or not len(ids):
            continue
        touching = np.isin(components, ids)
        ys, xs = np.nonzero(touching & solid)
        if (len(ys) and np.median(ys) > fy.max() and xs.min() < np.median(fx) < xs.max()
                and xs.max() - xs.min() >= (fx.max() - fx.min()) / 2):
            return touching, name
    return None


def _png(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def split_garment(parts, source, region):
    layers, assets, tags = [], {}, {}
    graph = deepcopy(parts.graph)
    for old in parts.layers:
        ident = old["id"]
        layer = deepcopy(old)
        bounds = layer["bounds"]
        x,y,w,h = (bounds[k] for k in ("x","y","width","height"))
        cut = region[y:y+h, x:x+w]
        data = parts.assets[layer["rgba"]["assetId"]]
        if cut.any():
            with Image.open(BytesIO(data)) as original:
                pixels = np.array(original)
            if np.any(cut & (pixels[:,:,3] > 0)):
                pixels[cut] = 0
                if not pixels[:,:,3].any():
                    continue
                data = _png(Image.fromarray(pixels))
                layer["rgba"]["sha256"] = sha256(data).hexdigest()
        layers.append(layer)
        tags[ident] = parts.source_tags[ident]
        assets[layer["rgba"]["assetId"]] = data
    number = len(parts.layers)
    ident = f"semantic-{number:03d}"
    while ident in parts.source_tags:
        number += 1
        ident = f"semantic-{number:03d}"
    visible = region & (source[:,:,3] > 0)
    yy,xx = np.nonzero(visible)
    x,y = int(xx.min()),int(yy.min())
    right,bottom = int(xx.max()+1),int(yy.max()+1)
    crop = source[y:bottom,x:right].copy()
    crop[~visible[y:bottom,x:right]] = 0
    data = _png(Image.fromarray(crop))
    assets[ident] = data
    tags[ident] = "body garment"
    graph["regions"].append({"id":ident,"role":"torso","confidence":0})
    layer = {"kind":"LayerAsset","schemaVersion":1,"id":ident,"regionId":ident,
             "rgba":{"assetId":ident,"sha256":sha256(data).hexdigest()},
             "bounds":{"x":x,"y":y,"width":right-x,"height":bottom-y},
             "provenance":{"origin":"reconstructed","confidence":0}}
    return PreparedLayers(graph, [layer,*layers], assets, tags, parts.unmapped_tags), ident


def recover_missing_garment(parts, provider, source_path, diagnostics):
    if any(r["role"] == "torso" for r in parts.graph["regions"]):
        return parts, {"status":"existing-torso"}
    checkpoint = provider.weights.parent / "see-through-parser/checkpoint-18000.pt"
    if not checkpoint.is_file():
        return parts, {"status":"parser-unavailable"}
    output = diagnostics / "garment-classes.png"
    provider.parse_garment(checkpoint, source_path, output)
    with Image.open(source_path) as image, Image.open(output) as mask:
        if mask.mode != "L" or mask.size != image.size:
            raise ValueError("garment parser raster differs from registered source")
        source, classes = np.array(image), np.array(mask)
    receipt = {"parserRevision":garment_parser.REVISION, "checkpointSha256":garment_parser.CHECKPOINT,
               "classesSha256":sha256(output.read_bytes()).hexdigest()}
    match = garment_region(classes, source[:,:,3])
    if match is None:
        return parts, receipt | {"status":"no-neck-supported-region"}
    region, label = match
    corrected, ident = split_garment(parts, source, region)
    return corrected, receipt | {"status":"applied", "observedLabel":label, "addedLayer":ident,
                                 "visiblePixels":int(np.count_nonzero(region & (source[:,:,3]>0)))}
