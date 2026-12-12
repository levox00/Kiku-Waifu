"""Bound the opacity of newly exposed, uncertain lash edges using the registered image."""
import numpy as np
from PIL import Image

from packages.runtime.render import read_layer
from services.generation.ear_depth import _box, _overlap
from services.generation.source_color import _store_png


def _patch(layer, box, assets):
    """Align the provider crop to a small rectangle in the original working grid."""
    left, top, right, bottom = box
    tile = Image.new("RGBA", (right-left, bottom-top))
    x, y = _box(layer)[:2]
    tile.paste(read_layer(layer, assets), (x-left, y-top))
    return tile


def _bound_coverage(target, paint, transmission):
    # For each channel, even pure white behind AND above a dark stroke cannot
    # produce more than 255 - T * alpha * (255 - paint). Allow two levels for
    # quantization of rasterization/compositing. Round up to protect fine ink.
    deficit = 255. - paint.astype(float)
    ceiling = (257. - target.astype(float)) / np.maximum(1., deficit)
    bound = 255 * ceiling.min(axis=2) / np.maximum(1/255, transmission)
    return np.clip(np.ceil(bound), 1, 255).astype(np.uint8)


def _correction(parts, registered, link):
    by_id = {l["id"]: l for l in parts.layers}
    ear, face = (by_id[link[k]] for k in ("rear", "front"))
    tags = parts.source_tags
    if tags[ear["id"]] not in ("ears-l", "ears-r") or tags[face["id"]] != "face":
        return None
    side = tags[ear["id"]][-1]
    matches = [[l for l in parts.layers if tags[l["id"]] == prefix+side]
               for prefix in ("eyelash-", "irides-")]
    if any(len(group) != 1 for group in matches):
        return None
    (lash,), (iris,) = matches
    if "mask" in lash or not _overlap(_box(lash), _box(ear)):
        return None
    order = [l["id"] for l in parts.layers]
    if not order.index(face["id"]) < order.index(lash["id"]) < order.index(ear["id"]):
        return None

    box = _box(lash)
    target = np.asarray(registered.crop(box))
    ink = read_layer(lash, parts.assets)
    rgba = np.asarray(ink)
    alpha = rgba[:, :, 3]
    below = np.arange(box[1], box[3])[:, None] + .5 > sum(_box(iris)[1::2]) / 2
    eligible = (below & (alpha > 0) & (alpha < 128) & (rgba[:, :, :3].max(axis=2) < 128)
                & (target[:, :, 3] == 255))
    # Only material that was completely hidden and now lies over solid face paint.
    for layer in (ear, face):
        eligible &= np.asarray(_patch(layer, box, parts.assets))[:, :, 3] == 255
    if not eligible.any():
        return None

    background = Image.new("RGBA", ink.size)
    covers = []
    transmission = np.ones(alpha.shape)
    for layer in parts.layers:
        if layer is ear or layer is lash or not _overlap(_box(layer), box):
            continue
        plane = _patch(layer, box, parts.assets)
        if order.index(layer["id"]) < order.index(lash["id"]):
            background.alpha_composite(plane)
            continue
        # A visible sclera, iris, accessory or unknown material makes the
        # ownership uncertain. Allow only a faint hair edge and sclera fringe.
        tile_alpha = np.asarray(plane.getchannel("A"))
        limit = {"front hair": 64, "eyewhite-"+side: 15}.get(tags[layer["id"]], 0)
        eligible &= tile_alpha <= limit
        transmission *= 1. - tile_alpha / 255.
        covers.append(plane)

    cap = _bound_coverage(target[:, :, :3], rgba[:, :, :3], transmission)
    eligible &= cap < alpha
    if not eligible.any():
        return None

    def error(layer):
        canvas = Image.alpha_composite(background, layer)
        for cover in covers:
            canvas.alpha_composite(cover)
        return abs(np.asarray(canvas, dtype=np.int16)[:, :, :3] - target[:, :, :3])

    corrected = ink.copy()
    corrected.putalpha(Image.fromarray(np.where(eligible, cap, alpha)))
    before, after = error(ink), error(corrected)
    eligible &= (after <= before).all(axis=2) & (before.max(axis=2) - after.max(axis=2) > 8)
    if not eligible.any():
        return None
    return {"basis": "registered-lash-transmission-v1", "preparedLayerId": lash["id"],
            "occluder": ear["id"], "tag": tags[lash["id"]],
            "pixels": [{"x": int(x+box[0]), "y": int(y+box[1]), "rgba": rgba[y, x].tolist(),
                        "alpha": int(cap[y, x])} for y, x in zip(*np.nonzero(eligible))]}


def revealed_lashes(parts, registered, links):
    canvas = parts.graph["canvas"]
    if registered.mode != "RGBA" or registered.size != (canvas["width"], canvas["height"]):
        raise ValueError("Lash coverage requires an aligned RGBA raster")
    return [result for link in links if (result := _correction(parts, registered, link))]


def apply_coverage(image, bounds, record):
    """Replay on working PSD or rig material. Require a one-to-one, unaltered sample."""
    if record["basis"] != "registered-lash-transmission-v1":
        raise ValueError("Unknown lash coverage basis")
    result = image.copy()
    for entry in record["pixels"]:
        x, y = entry["x"] - bounds["x"], entry["y"] - bounds["y"]
        before = tuple(entry["rgba"])
        alpha = entry["alpha"]
        if (not (0 <= x < image.width and 0 <= y < image.height)
                or result.getpixel((x, y)) != before or not 0 < alpha < before[3] < 128):
            raise ValueError("Lash coverage does not match the original texel")
        result.putpixel((x, y), (*before[:3], alpha))
    return result


def apply_rig_coverage(rig, graph, assets, records):
    roles = {r["id"]: r["role"] for r in graph["regions"]}
    for record in records:
        lineage = {"preparedLayerId": record["preparedLayerId"], "fragment": "whole"}
        layers = [l for l in rig["layers"] if l.get("lineage") == lineage]
        if len(layers) != 1:
            raise ValueError("Ambiguous exposed lash")
        layer = layers[0]
        ident = layer["rgba"]["assetId"]
        expected = {"eyelash-l": "eye_l", "eyelash-r": "eye_r"}.get(record["tag"])
        if (roles[layer["regionId"]] != expected or "mask" in layer
                or sum(l["rgba"]["assetId"] == ident for l in rig["layers"]) != 1):
            raise ValueError("Exposed lash requires a unique eye texture")
        image = apply_coverage(read_layer(layer, assets), layer["bounds"], record)
        layer["rgba"] = _store_png(assets, ident, image)
