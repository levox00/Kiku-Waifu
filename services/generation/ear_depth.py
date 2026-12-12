"""Infer a face/ear stacking relation from registered, visible image evidence."""
from collections import defaultdict

import numpy as np
from PIL import Image

from packages.runtime.render import read_layer


def _box(layer):
    b = layer["bounds"]
    return b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"]


def _overlap(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _center(layer, image):
    y, x = np.nonzero(np.asarray(image.getchannel("A")) >= 128)
    if not len(x):
        return None
    return np.array([x.mean(), y.mean()]) + .5 + _box(layer)[:2]


def _compare(stack, face, ear, pupil, direction, raster, images):
    """Compare the two composites in the ear's own rectangle, including foreground hair."""
    x, y, right, bottom = _box(ear)
    region = x, y, right, bottom
    source = np.asarray(raster.crop(region), dtype=np.int16)
    if not np.all(source[:, :, 3] == 255):
        return None

    def render(entries):
        result = Image.new("RGBA", (right-x, bottom-y))
        for layer in entries:
            if _overlap(_box(layer), region):
                a, b = _box(layer)[:2]
                result.alpha_composite(images[layer["id"]], (a-x, b-y))
        return np.asarray(result, dtype=np.int16)

    proposed = list(stack)
    proposed.remove(ear)
    proposed.insert(proposed.index(face), ear)
    current, covered = render(stack), render(proposed)
    if not np.array_equal(current[:, :, 3], covered[:, :, 3]):
        return None
    before, after = [np.max(abs(a[:, :, :3] - source[:, :, :3]), axis=2) for a in (current, covered)]
    change = before - after
    affected = (current[:, :, :3] != covered[:, :, :3]).any(axis=2)
    yy, xx = np.ogrid[y:bottom, x:right]
    under_eye = (yy+.5 > pupil[1]) & (direction*(xx+.5-pupil[0]) <= 0)
    # Require a central overlap with actual source support. A visible ear rim,
    # uncertain texture or independent ornament must not disappear to improve a mean.
    votes = change > 8
    if (np.count_nonzero(votes & under_eye) < 4 or votes.sum() < max(8, .5*affected.sum())
            or (change < -8).sum()*8 > votes.sum() or change.min() < -24
            or after[affected].sum()*2 > before[affected].sum()):
        return None
    return {"rear": ear["id"], "front": face["id"], "basis": "registered-ear-overlap-v1",
            "compared": int(affected.sum()), "improved": int(votes.sum()),
            "worsened": int((change < -8).sum()), "maxLoss": int(max(0, -change.min())),
            "errorBefore": int(before[affected].sum()), "errorAfter": int(after[affected].sum())}


def infer_occlusion(parts, registered):
    """Keep the original handoff and every texture. Only propose supported order changes."""
    roles = {r["id"]: r["role"] for r in parts.graph["regions"]}
    layers = parts.layers
    by_role = defaultdict(list)
    for index, layer in enumerate(layers):
        by_role[roles[layer["regionId"]]].append(index)
    if len(by_role["face_base"]) != 1 or not any(by_role["ear_"+s] for s in "lr"):
        return []
    if any(len(by_role["pupil_"+s]) != 1 for s in "lr"):
        return []
    canvas = parts.graph["canvas"]
    if registered.size != (canvas["width"], canvas["height"]):
        raise ValueError("Ear depth requires the registered material raster")
    face_index = by_role["face_base"][0]
    face = layers[face_index]
    images = {}
    pupils = {}
    for side in "lr":
        eye = layers[by_role["pupil_"+side][0]]
        pupils[side] = _center(eye, read_layer(eye, parts.assets))
        if pupils[side] is None:
            return []
    dx, dy = abs(pupils["l"] - pupils["r"])
    if dx < 12 or dy > .25*dx:
        return []
    result = []
    for side, other in (("l","r"), ("r","l")):
        if len(by_role["ear_"+side]) != 1:
            continue
        index = by_role["ear_"+side][0]
        ear = layers[index]
        region = _box(ear)
        if index <= face_index or not _overlap(region, _box(face)):
            continue
        direction = np.sign(pupils[side][0] - pupils[other][0])
        inner = region[0] if direction > 0 else region[2]
        if direction*(inner-pupils[side][0]) >= 0:
            continue
        # Do not restack through clothes, hair, jewellery or unknown objects.
        if any(roles[l["regionId"]].split("_")[0] not in {"eye", "eyebrow", "mouth", "nose", "pupil"}
               and _overlap(_box(l), region) for l in layers[face_index+1:index]):
            continue
        for layer in layers:
            if layer["id"] not in images and _overlap(_box(layer), region):
                images[layer["id"]] = read_layer(layer, parts.assets)
        center = _center(ear, images[ear["id"]])
        if center is None or direction*(center[0]-pupils[side][0]) <= 0:
            continue
        link = _compare(layers, face, ear, pupils[side], direction, registered.convert("RGBA"), images)
        if link:
            result.append(link)
    return result


def material_order(material, links):
    """Use stable layer IDs. Move only the verified back layer, keeping all others in order."""
    rows = list(material)
    for link in links:
        ids = [row[0] for row in rows]
        front, rear = ids.index(link["front"]), ids.index(link["rear"])
        if front >= rear or rows[front][1] != "face" or rows[rear][1] not in {"ears-l", "ears-r"}:
            raise ValueError("Ear occlusion does not match the prepared stack")
        rows.insert(front, rows.pop(rear))
    return rows


def apply_rig_order(rig, graph, links):
    """Preserve IDs, triangles, UVs and existing tie groups when inserting ahead of the face."""
    roles = {r["id"]: r["role"] for r in graph["regions"]}
    targets = defaultdict(list)
    for layer in rig["layers"]:
        source = layer.get("lineage", {}).get("preparedLayerId")
        if source and layer["lineage"]["fragment"] == "whole":
            targets[source].append(layer)
    for link in links:
        rear, front = targets[link["rear"]], targets[link["front"]]
        if (len(rear) != 1 or len(front) != 1 or roles[front[0]["regionId"]] != "face_base"
                or roles[rear[0]["regionId"]] not in {"ear_l", "ear_r"}):
            raise ValueError("Ambiguous face or ear after rigging")
        ear_meshes, face_meshes = ([m for m in rig["meshes"] if m["layerId"] == layer["id"]]
                                   for layer in (rear[0], front[0]))
        if not ear_meshes or not face_meshes:
            raise ValueError("Missing face or ear geometry")
        face_order = min(m["drawOrder"] for m in face_meshes)
        if all(m["drawOrder"] < face_order for m in ear_meshes):
            continue
        for m in rig["meshes"]:
            if m["layerId"] == rear[0]["id"]:
                m["drawOrder"] = face_order
            elif m["drawOrder"] >= face_order:
                m["drawOrder"] += 1


def keep_hidden_ears(cutouts, material, links, source_size, transform, overrides):
    """Keep fully occluded provider artwork editable, under proven opaque coverage only."""
    records = []
    for link in links:
        key = link["rear"]
        if any(row[0] == key for row in cutouts):
            continue
        _, name, bounds, texture = next(row for row in material if row[0] == key)
        # Transform output pixel edges in the original illustration to the local crop.
        local = np.array(transform[:2], dtype=float, copy=True)
        local[:, 2] -= [bounds["x"], bounds["y"]]
        backing = texture.transform(source_size, Image.Transform.AFFINE, tuple(local.ravel()),
                                    Image.Resampling.BILINEAR)
        box = backing.getchannel("A").getbbox()
        if not box:
            continue
        x, y, right, bottom = box
        tile = backing.crop(box)
        remaining = np.asarray(tile.getchannel("A")) > 0
        count = int(remaining.sum())
        covers = []
        for i in reversed(range(len(cutouts))):
            ident, _, origin, paint = cutouts[i]
            if ident == "inferred-backdrop" or ident in overrides:
                continue
            exposed = Image.new("L", tile.size)
            exposed.paste(paint.getchannel("A"), (origin["x"]-x, origin["y"]-y))
            blocked = remaining & (np.asarray(exposed) == 255)
            if blocked.any():
                remaining[blocked] = False
                covers.append(ident)
            if not remaining.any():
                rect = {"x": x, "y": y, "width": right-x, "height": bottom-y}
                cutouts.insert(i, (key, name+" (inferred)", rect, tile))
                overrides[key] = backing
                records.append({"id": key, "basis": "occluded-provider-paint", "estimatedPixels": count,
                                "coveredBy": covers, "behind": link["front"]})
                break
    return records
