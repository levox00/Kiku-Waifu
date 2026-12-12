"""Reconstruct the hidden oral surface of a coherent, weakly segmented lip stroke."""

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import label


def _interior(component, rgba, skin):
    """Paint a local lens that joins the two observed corners of the closed mouth."""
    ys, xs = np.nonzero(component)
    left, right = xs.min(), xs.max() + 1
    width = right - left
    # Estimate the seam from all covered columns, including asymmetric smiles.
    mass = rgba[:, :, 3] * component
    centers = np.array([np.average(ys[xs == x] + .5, weights=mass[ys[xs == x], x])
                        for x in range(left, right)])
    outline = np.median(rgba[component, :3], axis=0)
    material = .5 * skin + .5 * outline
    def tone(tint):
        return tuple(np.rint(np.clip(material * tint, 0, 255)).astype(int))
    shadow = tone([.93, .71, .78])
    tissue = tone([1., .86, .91])
    tongue = tone([1.02, .96, .99])
    t = np.linspace(0, 1, max(8, width * 4))
    x = left + .5 + t * (width - 1)
    seam = np.interp(x, np.arange(left, right) + .5, centers)
    aperture = np.sin(np.pi * t) ** .65
    upper = seam - width * .20 * aperture
    lower = seam + width * .28 * aperture
    scale = 4
    top = int(np.floor(upper.min())) - 1
    height = int(np.ceil(lower.max())) - top + 2
    patch = Image.new("RGBA", ((width + 2) * scale, height * scale))
    draw = ImageDraw.Draw(patch)
    def band(start, end, color):
        a = np.column_stack(((x-left+1)*scale, (start-top)*scale))
        b = np.column_stack(((x-left+1)*scale, (end-top)*scale))
        draw.polygon([tuple(pt) for pt in np.vstack((a, b[::-1]))], fill=color)
    band(upper, lower, shadow)
    band(upper + .22 * (lower-upper), lower, tissue)
    band(lower - .34 * aperture * (lower-upper), lower, tongue)
    return patch.resize((width + 2, height), Image.Resampling.LANCZOS), (left-1, top)


def add_faint_mouth(stack):
    """Return a synthesized cavity ID only for a localized stroke with collapsed solid support."""
    from image2live2d.irr.schema import SemanticRole
    from image2live2d.core.types import Layer

    lips, faces = stack.by_role(SemanticRole.mouth), stack.by_role(SemanticRole.face_base)
    if len(lips) != 1 or len(faces) != 1 or stack.by_role(SemanticRole.mouth_cavity):
        return None
    lip = lips[0]
    with Image.open(lip.texture_path) as image:
        rgba = np.asarray(image.convert("RGBA"))
    alpha = rgba[:, :, 3]
    if np.count_nonzero((alpha >= 64).any(axis=0)) != 1:
        return None
    mask = alpha >= max(12, int(alpha.max()) // 4)
    groups, _ = label(mask, structure=np.ones((3, 3), dtype=bool))
    masses = np.bincount(groups[mask], weights=alpha[mask])
    component = groups == masses.argmax()
    ys, xs = np.nonzero(component)
    width, height = np.ptp(xs) + 1, np.ptp(ys) + 1
    if masses.max() < .80 * masses.sum() or width < 4 or height > .40 * width:
        return None
    with Image.open(faces[0].texture_path) as face:
        coverage = face.getchannel("A").point(lambda a: 255 if a >= 64 else 0)
        bounds = coverage.getbbox()
        cx, cy = int(np.median(xs)), int(np.median(ys))
        if not bounds or not coverage.getpixel((cx, cy)):
            return None
        x0, y0, x1, y1 = bounds
        if width > (x1-x0)*.65 or cy < (y0+y1)/2:
            return None
        # Sample the nearby face so the inner surface follows the painting's lighting.
        area = (max(0,cx-width), max(0,cy-width//2), min(face.width,cx+width+1), min(face.height,cy+width//2+1))
        local = np.asarray(face.crop(area).convert("RGBA"))
        skin = np.median(local[local[:,:,3] >= 64, :3], axis=0)
    patch, origin = _interior(component, rgba, skin)
    image = Image.new("RGBA", (lip.width, lip.height))
    image.paste(patch, origin)
    path = lip.texture_path.with_name(f"{lip.draw_order}_mouth_cavity.png")
    image.save(path)
    layer = Layer(path.stem, SemanticRole.mouth_cavity, path, lip.draw_order, lip.width, lip.height, lip.bbox)
    stack.layers.insert(stack.layers.index(lip), layer)
    return layer.id
