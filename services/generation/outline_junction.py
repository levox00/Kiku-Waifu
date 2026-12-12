"""Infer which of two flat materials owns a shared stroke from visible T-junctions."""
import numpy as np
from scipy import ndimage
from skimage.morphology import skeletonize


_NEIGHBORS = np.ones((3, 3), dtype=bool)


def _bridge_stroke(ink, front_paint, rear_paint, fields, owner, diameter):
    """Follow a visible contour between two sections with paint on both sides."""
    starts = np.diff(np.pad(ink.view(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, left = np.where(starts == 1)
    _, right = np.where(starts == -1)
    width = right - left
    valid = (width >= max(2, diameter * .5)) & (width <= 1.65 * diameter)
    rows, left, right = rows[valid], left[valid], right[valid]
    if not rows.size:
        return
    # One antialiased edge can lie between the exact line and either paint.
    # Padding is empty so a stroke on the image boundary gains no extra vote.
    def flanks(paint):
        padded = np.pad(paint, ((0, 0), (2, 2)))
        return (padded[rows, left] | padded[rows, left+1],
                padded[rows, right+2] | padded[rows, right+3])

    fl, fr = flanks(front_paint)
    rl, rr = flanks(rear_paint)
    centers = (left + right - 1) // 2
    for behind, other_behind, foreground in ((rr, rl, fl), (rl, rr, fr)):
        care = np.flatnonzero(behind & ~other_behind)
        if not care.size:
            continue
        tracks = np.zeros(ink.shape, bool)
        tracks[rows[care], centers[care]] = True
        ids, _ = ndimage.label(tracks, structure=_NEIGHBORS)
        labels = ids[rows[care], centers[care]]
        for track in np.split(care[np.argsort(labels, kind="stable")],
                              np.flatnonzero(np.diff(np.sort(labels)))+1):
            ys = rows[track]
            anchors = np.flatnonzero(foreground[track])
            if (anchors.size < diameter or ys[-1]-ys[0] < 2*diameter
                    or np.any(np.diff(ys) != 1)):
                continue
            # At a fork two runs can meet, or the ink can broaden into a fill.
            # Stay on unbranched sections of locally consistent line width.
            edges = right[track] - left[track]
            cuts = np.flatnonzero(np.abs(np.diff(edges)) > max(2, .3*diameter)) + 1
            for section in np.split(np.arange(track.size), cuts):
                hits = section[foreground[track[section]]]
                for supported in np.split(hits, np.flatnonzero(np.diff(hits) > 6*diameter)+1):
                    if supported.size < diameter:
                        continue
                    for j in track[supported[0]:supported[-1]+1]:
                        line = fields[rows[j], left[j]:right[j]]
                        line[line == 3-owner] = owner


def _junction_owner(skeleton, fields, center, radius):
    """The uninterrupted bar belongs to the material opposite the terminating stem."""
    y, x = center
    half = radius + 2
    height, width = fields.shape
    if min(y, x, height-y-1, width-x-1) < 2*radius+2:
        return None
    patch = skeleton[y-half:y+half+1, x-half:x+half+1]
    rows, cols = np.ogrid[-half:half+1, -half:half+1]
    distance = np.hypot(rows, cols)
    connected = ndimage.binary_propagation(patch & (distance <= 3), structure=_NEIGHBORS,
                                           mask=patch & (distance <= radius+1))
    ends, count = ndimage.label(connected & (distance >= radius-2), structure=_NEIGHBORS)
    if count != 3:
        return None
    rays = np.array([np.argwhere(ends == arm).mean(axis=0) - half for arm in (1, 2, 3)])
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    angles = rays @ rays.T
    pair_values = np.sort(angles[np.triu_indices(3, 1)])
    # A crossing, a sharp Y, or two nearly equally straight continuations are ambiguous.
    if pair_values[0] > -0.85 or pair_values[1] - pair_values[0] < 0.1:
        return None
    first, second = np.unravel_index(angles.argmin(), angles.shape)
    stem = rays[3-first-second]
    tangent = rays[first] - rays[second]
    tangent /= np.linalg.norm(tangent)
    normal = stem - (stem @ tangent) * tangent
    normal /= np.linalg.norm(normal)
    votes = []
    for scale in (1, 1.5, 2):
        offset = normal * radius * scale
        rear = fields[tuple(np.rint(center + offset).astype(int))]
        front = fields[tuple(np.rint(center - offset).astype(int))]
        if {rear, front} == {1, 2}:
            votes.append(int(front))
    if len(votes) >= 2 and len(set(votes)) == 1:
        return votes[0]
    return None


def resolve_shared_outline(fields, local_pixels, paints):
    """Update only supported ink at the interface; return inferred foreground or None."""
    first, second = fields == 1, fields == 2
    seam = ((first & ndimage.binary_dilation(second, structure=_NEIGHBORS))
            | (second & ndimage.binary_dilation(first, structure=_NEIGHBORS)))
    if not seam.any():
        return None
    rgb = local_pixels[:, :, :3]
    colors, counts = np.unique(rgb[seam], axis=0, return_counts=True)
    peak = counts.argmax()
    if counts[peak] < 0.6 * seam.sum():
        return None
    distance_to_ink = np.max(np.abs(rgb.astype(np.int16) - colors[peak]), axis=2)
    ink = (local_pixels[:, :, 3] >= 128) & (distance_to_ink <= 6)
    thickness = ndimage.distance_transform_edt(ink)
    line_radius = float(np.median(thickness[seam]))
    if line_radius < 1:
        return None
    skeleton = skeletonize(ink)
    degree = ndimage.convolve(skeleton.astype(np.uint8), _NEIGHBORS, mode="constant")
    forks = skeleton & (degree >= 4)
    if not forks.any():
        return None
    labels, _ = ndimage.label(ndimage.binary_dilation(forks, iterations=2), structure=_NEIGHBORS)
    distance_to_seam = ndimage.distance_transform_edt(~seam)
    owners = set()
    for label, box in enumerate(ndimage.find_objects(labels), 1):
        points = np.argwhere(forks[box] & (labels[box] == label))
        center = np.rint(points.mean(axis=0)).astype(int) + [box[0].start, box[1].start]
        radius = max(6, round(3 * thickness[tuple(center)]))
        if distance_to_seam[tuple(center)] <= radius:
            owner = _junction_owner(skeleton, fields, center, radius)
            if owner is not None:
                owners.add(owner)
    if len(owners) != 1:
        return None
    owner = owners.pop()
    # A different external stroke may meet the edge here. Only reassign a narrow
    # band of the measured seam ink, leaving flat fills and unrelated outlines intact.
    transfer = (fields == 3-owner) & ink & (distance_to_seam <= line_radius+1)
    points = np.argwhere(transfer)
    if not len(points):
        return None
    directions = []
    for _, paint in paints:
        nearest = ndimage.distance_transform_edt(~paint, return_distances=False, return_indices=True)
        delta = nearest[:, transfer].T - points
        directions.append(delta / np.maximum(1, np.linalg.norm(delta, axis=1))[:, None])
    # At tips and branches a neighboring exterior outline can share the same ink.
    # Require paint interiors on opposite sides within 45 degrees of a straight chord.
    bracketed = np.sum(directions[0] * directions[1], axis=1) <= -np.sqrt(0.5)
    movable = points[bracketed]
    fields[movable[:,0], movable[:,1]] = owner
    # A third foreground object may hide one paint without hiding the shared
    # outline. Trace only exact ink between observed front/rear contacts.
    line = (distance_to_ink == 0) & (local_pixels[:, :, 3] == 255)
    front_paint, rear_paint = paints[owner-1][1], paints[2-owner][1]
    diameter = max(2, round(2*line_radius))
    for transpose in (False, True):
        planes = (line, front_paint, rear_paint, fields)
        _bridge_stroke(*(p.T if transpose else p for p in planes), owner, diameter)
    return owner
