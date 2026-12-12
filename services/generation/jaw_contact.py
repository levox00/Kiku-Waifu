"""Trace the visible lower jaw where it meets neck material in the source image."""
import numpy as np


def _column_edge(pixels, owners, x, top, face, neck, radius):
    # Locate uninterrupted material evidence on both sides of the proposed cut.
    lo, hi = max(0, top - radius), min(owners.shape[0], top + radius + 1)
    labels = owners[lo:hi, x]
    above = np.flatnonzero(labels[:top-lo] == face)
    if not len(above) or top-lo-above[-1] > max(3, radius//2):
        return None
    valid = np.isin(labels, [0, face, neck]) & (pixels[lo:hi,x,3] == 255)
    left = np.flatnonzero(~valid[:above[-1]+1])
    right = np.flatnonzero(~valid[above[-1]+1:])
    start = int(left[-1]+1) if len(left) else 0
    stop = int(above[-1]+1+right[0]) if len(right) else hi-lo
    labels = labels[start:stop]
    values = pixels[lo+start:lo+stop,x,:3].astype(float) @ [0.2126,0.7152,0.0722]
    upper, lower = np.flatnonzero(labels == face), np.flatnonzero(labels == neck)
    if len(upper) < 3 or len(lower) < 3:
        return None
    face_paint = np.median(values[upper[:3]])
    neck_paint = np.median(values[lower[-3:]])
    contrast = min(face_paint,neck_paint) - values
    depth = float(contrast.max())
    if depth < 22:
        return None
    ink = np.flatnonzero(contrast >= max(20,.75*depth))
    if not len(ink) or np.any(np.diff(ink) != 1) or ink[0] == 0:
        return None
    # The first stable paint *after* the ink may be a cast shadow. Preserve it
    # on the neck even when the neck becomes much lighter farther down.
    after = np.arange(int(ink[-1])+1,len(values)-1)
    plateaus = after[(values[after]-values[ink].min() >= max(18,.45*depth))
                     & (np.abs(values[after+1]-values[after]) <= 4)]
    if not len(plateaus):
        return None
    end = int(plateaus[0]-1)
    next_neck = lower[lower > end]
    if not len(next_neck):
        return None
    return lo+start+end, lo+int(above[-1]), lo+start+int(next_neck[0])


def refine_jaw_contact(source, owners, entries):
    """Reassign only supported face/neck seam pixels. Coordinates are source pixel indices."""
    roles = {name:[i+1 for i, row in enumerate(entries) if row[1].casefold() == name]
             for name in ("face","neck")}
    if len(roles["face"]) != 1 or len(roles["neck"]) != 1:
        return None
    face, neck = roles["face"][0], roles["neck"][0]
    if neck >= face:
        return None
    # Clothing crossings can split one semantic layer into disjoint visible strips.
    neck_pixels = owners == neck
    fy, fx = np.where(owners == face)
    if not len(fy):
        return None
    width = int(np.ptp(fx))+1
    face_center_y = np.median(fy)
    radius = max(5, round(.055*width))
    pixels = np.asarray(source)
    edges = []
    for x in np.flatnonzero(neck_pixels.any(axis=0)):
        rows = np.flatnonzero(neck_pixels[:,x])
        for strip in np.split(rows,np.flatnonzero(np.diff(rows) > 1)+1):
            if len(strip) < 3 or strip[0] <= face_center_y:
                continue
            edge = _column_edge(pixels, owners, x, int(strip[0]), face, neck, radius)
            if edge is not None:
                edges.append((int(x), *edge))
                break
    if not edges:
        return None
    # Hair crossing the jaw, a detached mark or an ambiguous step breaks the trace.
    runs = []
    for e in edges:
        if not runs or e[0] != runs[-1][-1][0]+1 or abs(e[1]-runs[-1][-1][1]) > max(2, round(.008*width)):
            runs.append([])
        runs[-1].append(e)
    runs = [r for r in runs if len(r) >= max(4, round(.025*width))]
    if not runs:
        return None
    jaw, depths = [], []
    for run in runs:
        jaw.append({"x":run[0][0], "lastFaceY":[e[1] for e in run]})
        for x, end, last_face, first_neck in run:
            owners[min(last_face,end):end+1,x] = face
            owners[end+1:max(end,first_neck,last_face)+1,x] = neck
            below = owners[end+1:,x] == neck
            gap = np.flatnonzero(~below)
            depths.append(int(gap[0]) if len(gap) else len(below))
    return {"basis":"visible-ink-between-face-and-neck", "coordinates":"source-pixel-indices",
            "face":entries[face-1][0], "neck":entries[neck-1][0], "runs":jaw,
            "proposedLiftPx":int(max(1, min(round(.04*width), round(.30*np.median(depths)))))}


def jaw_exposure(group, face_alpha, neck_alpha, lift):
    """Opaque face pixels uncovered above a confirmed neck contact by the specified local lift."""
    if type(lift) is not int or lift < 1:
        raise ValueError("Jaw lift must be a positive distance in original pixels")
    hidden = np.zeros_like(face_alpha, dtype=bool)
    for run in group["runs"]:
        for i,y in enumerate(run["lastFaceY"]):
            x = run["x"]+i
            if not (0 <= x < hidden.shape[1] and 0 <= y < hidden.shape[0]-1):
                raise ValueError("Jaw contact outside the source canvas")
            if neck_alpha[y+1,x] != 255 or face_alpha[y,x] != 255:
                raise ValueError("Jaw contact differs from the registered cuts")
            eligible = face_alpha[max(0,y-lift+1):y+1,x][::-1] == 255
            stops = np.flatnonzero(~eligible)
            depth = int(stops[0]) if len(stops) else len(eligible)
            hidden[y+1-depth:y+1,x] = True
    return hidden
