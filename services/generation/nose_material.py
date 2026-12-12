"""Separate a small, isolated nose marking from a coarse facial paint field."""
from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage


@dataclass(frozen=True)
class Mark:
    mask: np.ndarray
    skin: np.ndarray
    eye_span: float
    depth: float


def _center(bounds, image):
    alpha = np.asarray(image.getchannel("A"), dtype=float)
    if not alpha.any():
        return None
    y, x = ndimage.center_of_mass(alpha)
    return np.array([bounds["x"] + x + .5, bounds["y"] + y + .5])


def find_mark(pixels, allowed, eyes, mouth):
    """Use only the current illustration, in the coordinate space of its nose crop.

    Restrict this recipe to frontal, flat-colour illustrations with a single
    compact detail and an unambiguous surrounding colour. Broad shadows, piercings
    touching a boundary and incomplete cuts need a different material model.
    """
    if any(p is None for p in (*eyes, mouth)):
        return None
    a, b = eyes
    mid = (a + b) / 2
    span = abs(a[0] - b[0])
    height = mouth[1] - mid[1]
    if (span < 12 or abs(a[1]-b[1]) > .2*span or abs(mid[0]-mouth[0]) > .25*span
            or not .3*span < height < 1.5*span or allowed.shape[1] < .7*span):
        return None
    # A narrowly cut existing nose should keep its own shape and attachment.
    ys, xs = np.nonzero(allowed)
    if len(xs) < .12*span**2 or np.ptp(xs) + 1 < .7*span:
        return None
    y, x = np.ogrid[:allowed.shape[0], :allowed.shape[1]]
    fraction = (y + .5 - mid[1]) / height
    center = mid[0] + fraction * (mouth[0] - mid[0])
    field = (abs(x + .5 - center) <= .21*span) & (fraction >= .16) & (fraction <= .82)
    visible = allowed & (pixels[:, :, 3] == 255)
    sample = visible & field
    if sample.sum() < max(24, .65 * field.sum()):
        return None
    rgb = pixels[:, :, :3].astype(np.int16)
    skin = np.rint(np.median(rgb[sample], axis=0)).astype(np.int16)
    error = np.max(abs(rgb - skin), axis=2)
    if np.mean(error[sample] <= 1) < .7:
        return None
    # Follow the anti-aliased contour only where it connects to confident paint.
    strong = sample & (error >= 10)
    labels, _ = ndimage.label(sample & (error >= 2), structure=np.ones((3, 3)))
    ids = np.unique(labels[strong])
    if len(ids) != 1 or strong.sum() < 2:
        return None
    mark = labels == ids[0]
    yy, xx = np.nonzero(mark)
    if (np.ptp(xx)+1 > .24*span or np.ptp(yy)+1 > .42*height or
            abs(xx.mean()+.5 - center[int(yy.mean()), 0]) > .13*span or
            not .27 <= (yy.mean()+.5-mid[1])/height <= .7):
        return None
    ring = ndimage.binary_dilation(mark, structure=np.ones((3, 3))) & ~mark
    if np.any(ring & (~sample | (error > 1))) or yy.min() == 0 or xx.min() == 0 or (
            yy.max()+1 == mark.shape[0] or xx.max()+1 == mark.shape[1]):
        return None
    # The nose tip is in front of the cheek plane. Its estimated projection
    # depth is limited by the distance to the eyes and interocular spacing.
    depth = min(yy.mean()+.5-mid[1], .35*span)
    return Mark(mark, skin.astype(np.uint8), float(span), float(depth))


def refine_source_nose(source, owners, entries, order, transform):
    """Move the coarse surround to a separate face fragment at original resolution."""
    tags = {}
    for index, (ident, name, bounds, image) in enumerate(entries, 1):
        tags.setdefault(name.casefold(), []).append((index, ident, bounds, image))
    names = ("face", "nose", "irides-l", "irides-r", "mouth")
    if any(len(tags.get(name, [])) != 1 for name in names):
        return None
    label, ident, _, _ = tags["nose"][0]
    face_id = tags["face"][0][1]
    if order.index(face_id) >= order.index(ident):
        return None
    region = Image.fromarray(owners == label).getbbox()
    if not region:
        return None
    x, y, right, bottom = region
    inverse = np.linalg.inv(transform)
    centers = []
    for name in names[2:]:
        _, _, bounds, image = tags[name][0]
        if image is None:
            return None
        point = _center(bounds, image)
        if point is None:
            return None
        centers.append((inverse @ [*point, 1])[:2] - [x, y])
    window = owners[y:bottom, x:right]
    detail = find_mark(np.asarray(source.crop(region)), window == label, centers[:2], centers[2])
    if detail is None:
        return None
    skin_id, fill_id = ident + "-surround", ident + "-backing"
    if skin_id in order or fill_id in order:
        return None
    entries.append((skin_id, "face - surrounding paint", None, None))
    order.insert(order.index(ident), skin_id)
    window[(window == label) & ~detail.mask] = len(entries)
    return {"mark": ident, "surround": skin_id, "face": face_id, "backing": fill_id,
            "movesWith": {skin_id: face_id, fill_id: face_id}, "coveredBy": {fill_id: ident},
            "basis": "isolated-paint-on-uniform-skin", "skinRGB": detail.skin.tolist(),
            "inferredPixels": int(detail.mask.sum())}


def add_backing(cutouts, group, size):
    """Only inferred pixels go into the backing. Original samples stay on the mark."""
    index = next(i for i, row in enumerate(cutouts) if row[0] == group["mark"])
    _, _, bounds, mark = cutouts[index]
    rgba = Image.new("RGBA", mark.size, (*group["skinRGB"], 255))
    rgba = Image.composite(rgba, Image.new("RGBA", mark.size), mark.getchannel("A"))
    ident = group["backing"]
    cutouts.insert(index, (ident, "face - beneath nose (inferred)", bounds.copy(), rgba))
    override = Image.new("RGBA", size)
    override.paste(rgba, (bounds["x"], bounds["y"]))
    return {ident: override}
