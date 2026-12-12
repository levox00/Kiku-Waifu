"""Give an assembled eye its own perspective inside the existing head warp."""

import numpy as np

from packages.runtime.pose import _warp, _warp_basis
from packages.runtime.render import read_layer


_YAW = "ParamAngleX"
_EYE_PARTS = ("eye", "eye_white", "pupil", "eye_closed")


def project_far_eye(rig, graph, assets):
    roles = {region["id"]: region["role"] for region in graph["regions"]}
    layers = {layer["id"]: layer for layer in rig["layers"]}
    by_role = {}
    for mesh in rig["meshes"]:
        role = roles[layers[mesh["layerId"]]["regionId"]]
        by_role.setdefault(role, []).append(mesh)
    face = by_role.get("face_base", [])
    parents = {mesh.get("deformerId") for mesh in face}
    if len(parents) != 1 or None in parents:
        return
    head = next((node for node in rig["deformers"] if node["id"] in parents and node["type"] == "warp"), None)
    apertures = {side: by_role.get(f"eye_white_{side}", by_role.get(f"eye_{side}", [])) for side in "lr"}
    if head is None or any(len(meshes) != 1 for meshes in apertures.values()):
        return
    keys = [key for key in rig["deformerKeyforms"] if key["deformerId"] == head["id"] and set(key["coordinates"]) == {_YAW}]
    axis = next((axis for axis in rig["parameters"] if axis["id"] == _YAW), None)
    if axis is None or {key["coordinates"][_YAW] for key in keys} != {axis[k] for k in ("minimum", "default", "maximum")}:
        return

    face_x = np.concatenate([np.asarray(mesh["vertices"])[:, 0] for mesh in face])
    xlo, xhi = float(face_x.min()), float(face_x.max())
    center, radius = (xlo + xhi) / 2, (xhi - xlo) / 2
    lattice = np.asarray(head["grid"]["points"])
    basis = _warp_basis(head["grid"])
    occupied = {node["id"] for node in rig["deformers"]}
    keyed_meshes = {key["meshId"] for key in rig["keyforms"] if _YAW in key["coordinates"]}

    eyes = {}
    for side, meshes in apertures.items():
        layer = layers[meshes[0]["layerId"]]
        alpha = read_layer(layer, assets).getchannel("A").point(lambda value: 255 if value >= 64 else 0)
        bounds = alpha.getbbox()
        if bounds is None or bounds[2] - bounds[0] < 4:
            return
        left, top, right, bottom = bounds
        eyes[side] = (layer["bounds"]["x"] + left, layer["bounds"]["x"] + right,
                      layer["bounds"]["y"] + (top + bottom) / 2)
    if radius <= 0 or np.prod([(left + right) / 2 - center for left, right, _ in eyes.values()]) >= 0:
        return

    for side, (left, right, y) in eyes.items():
        members = [mesh for part in _EYE_PARTS for mesh in by_role.get(f"{part}_{side}", [])]
        ident = f"{head['id']}-eye-{side}-perspective"
        if ident in occupied or any(mesh.get("deformerId") != head["id"] or mesh["id"] in keyed_meshes for mesh in members):
            continue
        anchor = (left + right) / 2
        normal = (anchor - center) / radius
        if abs(normal) >= 1:
            continue
        rest = np.array([[center, y], [left, y], [right, y]])
        forms = []
        for key in keys:
            value = key["coordinates"][_YAW]
            mapped = _warp(rest, basis, np.asarray(key["positions"]) - lattice)
            shift = float(mapped[0, 0] - center)
            scale = 1.
            if value != axis["default"] and shift * normal > 0:
                # The central surface displacement estimates sin(yaw). The local
                # tangent on the far side is more oblique than the head center.
                sine = min(abs(shift) / radius, .7)
                tangent = (1 - sine**2)**.5 - sine*abs(normal)/(1-normal**2)**.5
                inherited = (mapped[2, 0] - mapped[1, 0]) / (right - left)
                if inherited > 0:
                    scale = float(np.clip(tangent / inherited, .4, 1.))
            posed = lattice.copy()
            posed[:, 0] += (lattice[:, 0] - anchor) * (scale - 1)
            forms.append({"deformerId": ident, "coordinates": {_YAW: value}, "positions": posed.tolist()})
        if all(np.array_equal(form["positions"], lattice) for form in forms):
            continue
        rig["deformers"].append({"id": ident, "type": "warp", "parentId": head["id"],
                                "pivot": list(head["pivot"]), "grid": {**head["grid"], "points": lattice.tolist()},
                                "bakeParentWarp": True})
        rig["deformerKeyforms"].extend(forms)
        for mesh in members:
            mesh["deformerId"] = ident
