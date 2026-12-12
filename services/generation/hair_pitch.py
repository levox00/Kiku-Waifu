"""Orient an existing vertical hair keyform along the direction of its local opaque strand."""

import numpy as np

from packages.runtime.render import read_layer


def _row_runs(alpha):
    rows = []
    for row in alpha:
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        rows.append(list(zip(edges[::2], edges[1::2])))
    return rows


def _directions(mesh, layer, image):
    alpha = np.asarray(image.getchannel("A")) >= 128
    occupied = np.flatnonzero(alpha.any(axis=1))
    if occupied.size < 5:
        return np.zeros(len(mesh["vertices"]))
    top, bottom = occupied[[0, -1]]
    reach = max(3, round((bottom-top)*.2))
    rows = _row_runs(alpha)
    slopes = []
    for x, y in mesh["vertices"]:
        x -= layer["bounds"]["x"]
        row = int(np.clip(round(y-layer["bounds"]["y"]-.5), top, bottom))
        runs = rows[row]
        slope = 0.
        if runs:
            current = min(runs, key=lambda span: max(span[0]-x, x-span[1], 0))
            tip = sum(current)/2
            start = row
            # Stop at a split, a disconnected region or the broad cap at the root.
            for above in range(row-1, max(top-1, row-reach-1), -1):
                matches = [span for span in rows[above] if min(span[1],current[1]) > max(span[0],current[0])]
                if len(matches) != 1 or matches[0][1]-matches[0][0] > (bottom-top)*.65:
                    break
                current = matches[0]
                start = above
            run = row-start
            shift = tip-sum(current)/2
            if run >= max(3, reach//2) and abs(shift) >= 1:
                slope = float(np.clip(shift/run, -1., 1.))
        slopes.append(slope)
    return slopes


def _areas(points, triangles):
    a, b, c = points[triangles].transpose(1, 0, 2)
    ab, ac = b-a, c-a
    return ab[:, 0]*ac[:, 1] - ab[:, 1]*ac[:, 0]


def _safe_gain(rest, vertical, dx, triangles):
    """Keep at least a quarter of the original signed area throughout the interpolated key."""
    initial = _areas(rest, triangles)
    winding = np.sign(initial)
    def coefficients(end):
        final = _areas(end, triangles)
        middle = 2*_areas((rest+end)/2, triangles) - (initial+final)/2
        # The area is quadratic in time. Its three Bernstein coefficients bound it
        # on [0,1]; the neutral coefficient is identical for both paths.
        return np.array([middle, final])*winding
    candidate = vertical.copy()
    candidate[:, 0] += dx
    base = coefficients(vertical)
    loss = base-coefficients(candidate)
    decreasing = loss > 0
    if not decreasing.any():
        return 1.
    # At any fixed time the added displacement is X-only, so area is linear in gain.
    limit = np.min(.75*base[decreasing]/loss[decreasing])
    return float(np.clip(limit, 0., 1.))


def orient_pitch(rig, graph, assets):
    roles = {r["id"]:r["role"] for r in graph["regions"]}
    layers = {l["id"]:l for l in rig["layers"]}
    targets = {p for group in rig.get("physicsGroups",[]) if group.get("pendulum",{}).get("pitchDriverId")
               for p in group["outputs"]}
    keys = {}
    for key in rig["keyforms"]:
        if len(key["coordinates"])==1 and next(iter(key["coordinates"])) in targets:
            axis = next(iter(key["coordinates"]))
            keys.setdefault(key["meshId"],{}).setdefault(axis,[]).append(key)
    for mesh in rig["meshes"]:
        layer = layers[mesh["layerId"]]
        if mesh["id"] not in keys or roles[layer["regionId"]] not in ("hair_front","hair_side","hair_back"):
            continue
        slopes = np.asarray(_directions(mesh, layer, read_layer(layer,assets)))
        rest = np.asarray(mesh["vertices"],dtype=float)
        triangles = np.asarray(mesh["triangles"],dtype=int).reshape(-1,3)
        for forms in keys[mesh["id"]].values():
            shifts = []
            gain = 1.
            for key in forms:
                vertical = np.asarray(key["positions"],dtype=float)
                dx = slopes*(vertical[:,1]-rest[:,1])
                if dx.any():
                    shifts.append((key,dx))
                    gain = min(gain, _safe_gain(rest,vertical,dx,triangles))
            for key,dx in shifts:
                for position, offset in zip(key["positions"],dx,strict=True):
                    position[0] += float(gain*offset)
