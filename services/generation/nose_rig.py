"""Bind a verified nose mark to its own mesh inside the shared head warp."""
from io import BytesIO

import numpy as np
from PIL import Image
from scipy import ndimage

from packages.runtime.render import read_layer
from services.generation.nose_material import _center, find_mark
from services.generation.source_color import _store_png


def _attachment(mesh, points):
    """Sample the original mesh at each corner, including fractional body/breath deltas."""
    triangles = np.asarray(mesh["triangles"])
    vertices = np.asarray(mesh["vertices"])
    origins, b, c = vertices[triangles].transpose(1, 0, 2)
    u, v = b - origins, c - origins

    def cross(a, b):
        return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]

    det = cross(u, v)
    if np.any(abs(det) < 1e-10):
        return None
    diff = points[:, None] - origins
    first, second = cross(diff, v)/det, cross(u, diff)/det
    weights = np.stack((1-first-second, first, second), axis=-1)
    inside = weights.min(axis=-1) >= -1e-8
    if not inside.any(axis=1).all():
        return None
    index = inside.argmax(axis=1)
    bary = weights[np.arange(len(points)), index, :, None]
    selected = triangles[index]

    def project(positions):
        delta = np.asarray(positions) - vertices
        return (points + (delta[selected] * bary).sum(axis=1)).tolist()
    return project


def separate_nose(rig, graph, assets):
    """Split only opaque, one-to-one transferred artwork in an unpublished rig."""
    roles = {region["id"]: region["role"] for region in graph["regions"]}
    layers = {}
    for layer in rig["layers"]:
        layers.setdefault(roles[layer["regionId"]], []).append(layer)
    required = ("nose", "pupil_l", "pupil_r", "mouth", "face_base")
    if any(len(layers.get(name, [])) != 1 for name in required) or "face_surround" in layers:
        return
    base, left, right, mouth, face = (layers[name][0] for name in required)
    if "registeredRgbMask" not in base or "mask" in base or "lineage" not in base:
        return
    meshes = [mesh for mesh in rig["meshes"] if mesh["layerId"] == base["id"]]
    if len(meshes) != 1:
        return
    mesh = meshes[0]
    parent = mesh.get("deformerId")
    if (not parent or mesh.get("opacity", 1) != 1 or mesh.get("maskMeshIds")
            or any(mesh["id"] in other.get("maskMeshIds", []) for other in rig["meshes"])
            or not any(m["layerId"] == face["id"] and m.get("deformerId") == parent for m in rig["meshes"])):
        return
    keys = [k for k in rig["keyforms"] if k["meshId"] == mesh["id"]]
    yaw = next((p for p in rig["parameters"] if p["id"] == "ParamAngleX"), None)
    if (not yaw or yaw["default"] != 0 or not -90 <= yaw["minimum"] < 0 < yaw["maximum"] <= 90
            or any("ParamAngleX" in key["coordinates"] or "opacity" in key for key in keys)
            or not any(k["deformerId"] == parent and "ParamAngleX" in k["coordinates"]
                       for k in rig["deformerKeyforms"])):
        return
    bounds = base["bounds"]
    origin = np.array([bounds["x"], bounds["y"]])
    extent = np.array([bounds["width"], bounds["height"]])
    if not np.allclose(origin + np.asarray(mesh["uvs"])*extent, mesh["vertices"], rtol=0, atol=1e-6):
        return

    def anchor(layer):
        center = _center(layer["bounds"], read_layer(layer, assets))
        return center - origin if center is not None else None

    painted = np.array(read_layer(base, assets))
    mask_id = base["registeredRgbMask"]["assetId"]
    with Image.open(BytesIO(assets[mask_id])) as mask:
        copied = np.array(mask, dtype=bool)
    mark = find_mark(painted, copied, [anchor(left), anchor(right)], anchor(mouth))
    if mark is None:
        return
    # Extend the closest ink colour through the transparent margin. Straight-alpha
    # samplers interpolate RGB and alpha separately before compositing.
    x, y, end, bottom = Image.fromarray(mark.mask).getbbox()
    window = np.s_[y-1:bottom+1, x-1:end+1]
    selected = mark.mask[window]
    detail = painted[window].copy()
    outside = ~selected
    ny, nx = ndimage.distance_transform_edt(outside, return_distances=False, return_indices=True)
    detail[outside, :3] = detail[ny[outside], nx[outside], :3]
    detail[outside, 3] = 0
    h, w = selected.shape
    x0, y0 = int(origin[0])+x-1, int(origin[1])+y-1
    uv = np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.]])
    points = uv * [w, h] + [x0, y0]
    follow = _attachment(mesh, points)
    if follow is None:
        return
    lid = f"layer-{len(rig['layers']):04d}"
    mid = f"mesh-{len(rig['meshes']):04d}"
    region = "generated-" + lid + "-skin"
    if (lid in assets or lid + "-work-rgb" in assets or region in roles
            or any(l["id"] == lid for l in rig["layers"]) or any(m["id"] == mid for m in rig["meshes"])):
        raise ValueError("nose split would reuse a layer, region or mesh ID")
    # Mesh offsets are in the parent's local space. The head warp subsequently
    # applies the combined nod, turn and roll to both cheek and mark.
    forms = [{"meshId": mid, "coordinates": key["coordinates"].copy(), "positions": follow(key["positions"])}
             for key in keys]
    for angle in (yaw["minimum"], 0, yaw["maximum"]):
        dx = mark.depth * np.sin(np.deg2rad(angle))
        forms.append({"meshId": mid, "coordinates": {"ParamAngleX": angle},
                      "positions": (points + [dx, 0]).tolist()})

    painted[mark.mask, :3] = mark.skin
    copied[mark.mask] = False
    # The backing is inferred. Never certify it as a transferred source sample.
    base["registeredRgbMask"] = _store_png(assets, mask_id, Image.fromarray(copied))
    base["rgba"] = _store_png(assets, base["rgba"]["assetId"], Image.fromarray(painted))
    base["provenance"] = {"origin": "reconstructed", "confidence": 0}
    graph["regions"].append({"id": region, "role": "face_surround", "confidence": 0})
    rig["layers"].append({
        "kind": "LayerAsset", "schemaVersion": 1, "id": lid, "regionId": base["regionId"],
        "parentId": base["id"], "lineage": {**base["lineage"], "fragment": "nose-mark"},
        "bounds": {"x": x0, "y": y0, "width": w, "height": h},
        "rgba": _store_png(assets, lid, Image.fromarray(detail)),
        "registeredRgbMask": _store_png(assets, lid + "-work-rgb", Image.fromarray(selected)),
        "provenance": {"origin": "source_visible", "confidence": 0},
    })
    base["regionId"] = region
    base["lineage"] = {**base["lineage"], "fragment": "surround"}
    rig["meshes"].append({"id": mid, "layerId": lid, "deformerId": parent, "opacity": 1.,
                          "drawOrder": mesh["drawOrder"], "vertices": points.tolist(), "uvs": uv.tolist(),
                          "triangles": [[0, 1, 2], [0, 2, 3]]})
    rig["keyforms"].extend(forms)
