"""Prepare editable lip and skin surfaces for a closed, flat-painted mouth."""
import numpy as np
from PIL import Image
from scipy import ndimage


def _closed_strokes(rgb, labels, mouth, face):
    support = (labels == mouth) | (labels == face) | (labels == 0)
    if not np.any(labels == face):
        return None
    tones, counts = np.unique(rgb[labels == face], axis=0, return_counts=True)
    if counts.max() < .9 * counts.sum():
        return None
    skin = tones[counts.argmax()]
    contrast = np.max(np.abs(rgb.astype(np.int16) - skin), axis=2)
    regions, _ = ndimage.label(support & (contrast > 0), structure=np.ones((3, 3)))
    strokes = []
    for i, box in enumerate(ndimage.find_objects(regions), 1):
        pigment = regions[box] == i
        if not np.any(pigment & (labels[box] == mouth)):
            continue
        # A filled region (already-open mouth), texture, diagonal line or
        # multiple unrelated marks need a different material interpretation.
        height, width = pigment.shape
        top = pigment.argmax(axis=0)
        bottom = height-1-pigment[::-1].argmax(axis=0)
        thickness = pigment.sum(axis=0)
        if (width < 5 or width < 2.4 * height or
                thickness.max() > max(4, width * .22) or
                not np.array_equal(thickness, bottom-top+1)):
            return None
        strokes.append((width, i, box))
    if len(strokes) not in (1, 2):
        return None
    strokes.sort(reverse=True)
    width, seam_id, box = strokes[0]
    if width < 12:
        return None
    seam = regions == seam_id
    if (contrast[seam].max() < 32 or seam[box].sum(axis=0).max() > max(4,width*.15) or
            np.quantile(seam[box].sum(axis=0), .5) < 3 or
            np.mean(labels[seam] == mouth) < .45):
        return None
    interior = ndimage.binary_erosion(seam)
    if not interior.any():
        return None
    ink, counts = np.unique(rgb[interior], axis=0, return_counts=True)
    if counts.max() < .9 * counts.sum():
        # A visible tongue, teeth or a second internal pigment needs its own
        # material. Do not recast an already painted opening as a closed seam.
        return None
    crease = np.zeros_like(seam)
    if len(strokes) == 2:
        short, crease_id, other = strokes[1]
        if (short > width * .72 or other[0].start < box[0].stop or
                other[0].stop - box[0].stop > width * .45 or
                other[1].start < box[1].start or other[1].stop > box[1].stop):
            return None
        crease = regions == crease_id
    return seam, crease, skin, box


def refine_mouth(source, owners, entries, order):
    """Split only when the observed ink and surrounding skin support local opening."""
    tags = {}
    for index, (ident, name, *_) in enumerate(entries, 1):
        tags.setdefault(name.casefold(), []).append((index, ident))
    if any(len(tags.get(name, [])) != 1 for name in ("mouth", "face")):
        return None
    mouth, mouth_id = tags["mouth"][0]
    face, face_id = tags["face"][0]
    if order.index(face_id) >= order.index(mouth_id):
        return None
    coarse = Image.fromarray(owners == mouth).getbbox()
    if coarse is None:
        return None
    l, t, r, b = coarse
    w = r - l
    if w < 12 or w > source.width * .65 or b - t > w:
        return None
    pad = round(w * .85)
    x, y = max(0, l - pad), max(0, t - pad)
    right, bottom = min(source.width, r + pad), min(source.height, b + pad)
    rgba = np.asarray(source.crop((x, y, right, bottom)))
    window = owners[y:bottom, x:right]
    found = _closed_strokes(rgba[:, :, :3], window, mouth, face)
    if found is None:
        return None
    seam, crease, skin, (rows, cols) = found
    width = cols.stop - cols.start
    patch = (max(0, cols.start-round(width*.22)), max(0, rows.start-round(width*.46)),
             min(right-x, cols.stop+round(width*.22)), min(bottom-y, rows.stop+round(width*.72)))
    left, top, end, base = patch
    painted = seam | crease
    selection = np.zeros_like(seam)
    selection[top:base, left:end] = True
    if (np.any(selection & ~np.isin(window, (0, mouth, face))) or
            np.any(selection & (rgba[:, :, 3] != 255)) or
            np.any(selection & ~painted & np.any(rgba[:, :, :3] != skin, axis=2)) or
            np.any(painted & ~selection) or min(cols.start-left,end-cols.stop) < width*.15):
        return None
    outside = (window == mouth) & ~selection
    if np.any(outside & ((rgba[:,:,3] != 255) | np.any(rgba[:,:,:3] != skin,axis=2))):
        return None
    occupied = seam[:, cols]
    upper = occupied.argmax(axis=0)
    lower = occupied.shape[0] - 1 - occupied[::-1].argmax(axis=0)
    middle = (upper + lower) / 2
    xx = np.arange(window.shape[1])
    yy = np.arange(window.shape[0])[:, None]
    center = np.interp(xx, np.arange(cols.start, cols.stop), middle)
    # Keep one observed interior row as a palette seed for a separately
    # identified, inferred cavity. The two rims share the original ink at rest.
    core = seam & (yy == np.floor(center))
    roles = {"upperSkin":selection & ~painted & (yy < center),
             "lowerSkin":selection & ~painted & (yy >= center),
             "upperRim":seam & ~core & (yy < center), "lowerRim":seam & ~core & (yy >= center)}
    if crease.any():
        roles["lowerLipMark"] = crease
    ids = {"seam":mouth_id}
    for key in roles:
        ident = mouth_id + "-" + key
        if ident in order or not roles[key].any():
            return None
        ids[key] = ident
    # Commit only after every check has passed. Residual coarse mouth skin is face.
    window[outside] = face
    window[core] = mouth
    titles = {"upperSkin":"skin above mouth", "lowerSkin":"skin below mouth",
              "upperRim":"upper mouth line", "lowerRim":"lower mouth line", "lowerLipMark":"lower lip mark"}
    for role, mask in roles.items():
        entries.append((ids[role], titles[role], None, None))
        window[mask] = len(entries)
    insert = order.index(mouth_id)+1
    order[insert:insert] = [ids[k] for k in roles]
    return {"basis":"closed-painted-seam", "parts":ids, "face":face_id,
            "panel":[x+left,y+top,x+end,y+base], "seamLeft":x+cols.start,
            "seamY":[float(v+y) for v in middle], "cavity":"unobserved"}
