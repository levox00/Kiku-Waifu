"""Transfer registered artwork into uniquely mapped, fully visible neutral material."""

from collections import Counter
from hashlib import sha256
from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter

from packages.runtime.render import RigRenderer


def _interior(mask):
    interior = np.asarray(Image.fromarray(mask).convert("L").filter(ImageFilter.MinFilter(3))) > 0
    interior[[0, -1], :] = False
    interior[:, [0, -1]] = False
    return interior


def _record_samples(texels, bounds, eligible, seen, selected):
    """Keep only one-to-one pixel-edge-aligned samples across every mesh on this layer."""
    sampled = texels >= 0
    counts = np.bincount(texels[sampled], minlength=seen.size)
    conflicts = (counts > 1) | ((counts > 0) & seen)
    ys, xs = np.nonzero(sampled & eligible)
    local_x, local_y = xs - bounds["x"], ys - bounds["y"]
    width, height = bounds["width"], bounds["height"]
    addresses = texels[ys, xs]
    same = ((local_x >= 0) & (local_x < width) & (local_y >= 0) & (local_y < height)
            & (addresses == local_y * width + local_x))
    selected[addresses[same]] = True
    selected[conflicts] = False
    seen |= counts > 0


def _store_png(assets, ident, image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    data = buffer.getvalue()
    assets[ident] = data
    return {"assetId": ident, "sha256": sha256(data).hexdigest()}


def transfer_source_color(rig, assets, registered):
    """Update an unpublished rig's textures and bind its pixel-exact transfer masks."""
    renderer = RigRenderer(rig, assets)
    if registered.mode != "RGBA" or registered.size != renderer.size:
        raise ValueError("RGB transfer requires a registered RGBA raster on the rig canvas")
    source = np.asarray(registered)
    occupied = np.zeros(renderer.size[::-1], dtype=bool)
    mesh_layers = {m["id"]: m["layerId"] for m in rig["meshes"]}
    layers = {layer["id"]: layer for layer in rig["layers"]}
    asset_uses = Counter(layer["rgba"]["assetId"] for layer in layers.values())
    masks = {}
    for mesh_id, plane, texels in renderer.neutral_samples():
        layer_id = mesh_layers[mesh_id]
        layer = layers[layer_id]
        alpha = np.asarray(plane.getchannel("A"))
        eligible = (alpha == 255) & ~occupied & (source[:, :, 3] == 255)
        occupied |= alpha > 0
        # A shared image with different layer coordinate frames has no unique material binding.
        if asset_uses[layer["rgba"]["assetId"]] != 1:
            continue
        bounds = layer["bounds"]
        if layer_id not in masks:
            count = bounds["width"] * bounds["height"]
            masks[layer_id] = (np.zeros(count, dtype=bool), np.zeros(count, dtype=bool))
        _record_samples(texels, bounds, _interior(eligible), *masks[layer_id])

    for layer_id, (_, selected) in masks.items():
        if not selected.any():
            continue
        layer = layers[layer_id]
        bounds = layer["bounds"]
        selected = selected.reshape(bounds["height"], bounds["width"])
        ys, xs = np.nonzero(selected)
        ident = layer["rgba"]["assetId"]
        with Image.open(BytesIO(assets[ident])) as image:
            pixels = np.array(image)
        pixels[ys, xs, :3] = source[ys + bounds["y"], xs + bounds["x"], :3]
        mask_id = layer_id + "-work-rgb"
        if mask_id in assets:
            raise ValueError("RGB transfer mask asset ID already in use")
        layer["rgba"] = _store_png(assets, ident, Image.fromarray(pixels))
        layer["registeredRgbMask"] = _store_png(assets, mask_id, Image.fromarray(selected))
