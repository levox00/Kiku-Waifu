"""Registered reference, guide and edit mask for one local material completion."""
import numpy as np
from PIL import Image
from scipy import ndimage
from hashlib import file_digest


def load_contour_guide(job, base, size):
    digest = job.get("contourGuideSha256")
    if digest is None:
        return None
    path = base/"contour-guide.png"
    with path.open("rb") as stream:
        if file_digest(stream,"sha256").hexdigest()!=digest:
            raise ValueError("The cheek contour guide differs from its request")
        stream.seek(0)
        with Image.open(stream) as guide:
            if guide.mode!="RGBA" or guide.size!=size:
                raise ValueError("Contour guide must use the source pixel grid")
            return guide.copy()


def local_views(original, visible, hidden, occluder, *, flat_fill=False, cavity_guide=False, contour=None):
    # Work in a local context so each disappearing edge spans several latent cells.
    l, t, r, b = Image.fromarray(hidden).getbbox()
    box = (max(0, l-42), max(0, t-42), min(original.width, r+42), min(original.height, b+42))
    l, t, r, b = box
    crop = original.crop(box)
    visible, hidden, occluder = (v[t:b, l:r] for v in (visible, hidden, occluder))
    area = occluder & (ndimage.distance_transform_edt(~hidden) <= 16)
    # Initialize the missing strip using only nearby interior pixels of this part.
    # The noise trajectory below then synthesizes the texture within that strip.
    interior = ndimage.binary_erosion(visible, iterations=1)
    indices = ndimage.distance_transform_edt(~(interior if interior.any() else visible),
                                              return_distances=False, return_indices=True)
    guide = np.array(crop)
    guide[area] = guide[indices[0][area], indices[1][area]]
    if flat_fill and interior.any():
        # A long dark outline nearest to a reveal can otherwise streak across an
        # entire pale cheek. Only use a single fill when that paint dominates locally.
        colors,counts = np.unique(np.asarray(crop)[interior],axis=0,return_counts=True)
        peak = int(counts.argmax())
        if counts[peak] >= .6*counts.sum():
            guide[area] = colors[peak]
    if cavity_guide:
        # A closed ink line identifies the palette, but does not show the
        # cavity paint. Give FLUX a dim, separate value derived from this face.
        ink = np.median(np.asarray(crop)[visible],axis=0)
        nearby = ~(occluder | visible)
        if nearby.any():
            face = np.median(np.asarray(crop)[nearby],axis=0)
            guide[area] = np.rint(.89*ink+.11*face).astype(np.uint8)
    if contour is not None:
        rgba = np.asarray(contour.crop(box))
        use = area & (rgba[:,:,3]==255)
        guide[use] = rgba[use,:3]
    scale = min(3., 704 / max(crop.size))
    size = tuple(max(64, round(v*scale/16)*16) for v in crop.size)
    edit = Image.fromarray(area).resize(size, Image.Resampling.NEAREST)
    return box, crop.resize(size, Image.Resampling.BICUBIC), Image.fromarray(guide).resize(size, Image.Resampling.BICUBIC), edit
