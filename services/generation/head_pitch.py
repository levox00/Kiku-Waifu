"""Fit the vertical head turn to the visible head and neck attachment."""

import numpy as np
from scipy import ndimage

from packages.runtime.render import RigRenderer


_PITCH = "ParamAngleY"


def _visible_neck(rig, assets, neck_ids):
    renderer = RigRenderer(rig, assets)
    remaining = np.ones(renderer.size[::-1], dtype=np.float32)
    neck = np.zeros_like(remaining)
    for ident, image in renderer.posed_planes({}, front_first=True):
        alpha = np.asarray(image.getchannel("A"), dtype=np.float32) / 255
        if ident in neck_ids:
            neck += alpha*remaining
        remaining *= 1-alpha
    labels,count = ndimage.label(neck>=.5)
    if not count:
        return None
    size = np.bincount(labels.ravel())[1:]
    yy,xx = np.nonzero(labels==1+size.argmax())
    height = np.ptp(yy)+1
    if height < 4 or size.max()<height*3:
        return None
    return float(np.median(xx)), float(yy.min()), float(yy.max()+1), float(np.ptp(xx)+1)


def _pitch_positions(points, center_x, pivot, radius, head_crown, throat_span, angle):
    x,y = points.T
    side = (x-center_x)/radius
    dome = np.sqrt(np.maximum(0,1-side**2))
    # Keep the head's forehead and chin in one local coordinate frame.
    # Regions far above or outside the face have less projected depth.
    forehead_distance = np.maximum(0,head_crown-y)
    coverage = np.maximum(0,1-forehead_distance/max(throat_span,1))
    depth = throat_span*.46*(.72+.28*dome)*coverage
    bend = (y-pivot)*(np.cos(angle)-1)-depth*np.sin(angle)
    result = points.copy()
    result[:,1] += bend
    return result.tolist()


def anchor_head_pitch(rig, graph, assets):
    role_by_region = {r["id"]:r["role"] for r in graph["regions"]}
    roles = {l["id"]:role_by_region[l["regionId"]] for l in rig["layers"]}
    face = [m for m in rig["meshes"] if roles[m["layerId"]]=="face_base"]
    neck = [m for m in rig["meshes"] if roles[m["layerId"]]=="neck" and not m.get("deformerId")]
    if not face or not neck or "torso" not in roles.values():
        return
    parents = {m["deformerId"] for m in face}
    if len(parents)!=1 or None in parents:
        return
    head = next((d for d in rig["deformers"] if d["id"] in parents and d["type"]=="warp"),None)
    if head is None:
        return
    forms = [k for k in rig["deformerKeyforms"] if k["deformerId"]==head["id"] and set(k["coordinates"])=={_PITCH}]
    parameter = next((p for p in rig["parameters"] if p["id"]==_PITCH), None)
    if parameter is None or {k["coordinates"][_PITCH] for k in forms}!={parameter[key] for key in ("minimum","default","maximum")}:
        return
    neck_ids = {m["id"] for m in neck}
    if any(k["meshId"] in neck_ids and _PITCH in k["coordinates"] for k in rig["keyforms"]):
        return
    contact = _visible_neck(rig,assets,neck_ids)
    if contact is None:
        return
    center_x, neck_top, collar, neck_width = contact
    y_span = collar-neck_top
    face_points = np.concatenate([m["vertices"] for m in face])
    face_x,face_y = face_points.T
    if np.ptp(face_x)<neck_width or neck_top<=np.median(face_y) or y_span>np.ptp(face_y)/2:
        return
    head_crown = float(face_y.min())
    head_height = float(np.ptp(face_y))
    pivot = neck_top-y_span/3
    # Once the projected turning path exceeds the visible neck height,
    # the attachment would demand texture a single image has not supplied.
    sweep = min(.42,float(np.arctan2(y_span,head_height*.55)))
    radius = float(np.ptp(face_x)/2)
    lattice = np.asarray(head["grid"]["points"],dtype=float)
    for key in forms:
        value = key["coordinates"][_PITCH]
        direction = np.sign(value-parameter["default"])
        angle = direction*sweep
        key["positions"] = _pitch_positions(lattice,center_x,pivot,radius,head_crown,y_span,angle)
        for mesh in neck:
            rest = np.asarray(mesh["vertices"],dtype=float)
            distance = np.clip((collar-rest[:,1])/y_span,0,1)
            attachment = distance*distance*(3-2*distance)
            amount = y_span*((1-np.cos(angle))+abs(np.sin(angle))/(4 if direction<0 else 6))
            corrected = rest.copy()
            corrected[:,1] += amount*attachment
            rig["keyforms"].append({"meshId":mesh["id"],"coordinates":{_PITCH:value},"positions":corrected.tolist()})
