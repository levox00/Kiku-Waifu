"""Reproduce the native parts inventory from checked stage artifacts."""

import json
from hashlib import sha256
from packages.runtime.registration import raster_registration


def _id(prefix, *identity):
    encoded = json.dumps(identity, ensure_ascii=True, separators=(",", ":")).encode()
    return prefix + "-" + sha256(encoded).hexdigest()


def parts_manifest(job, rig, graph, decomposition, request, source_size, work_size, *,
                   registered_digest=None, source_orientation=1):
    tags = decomposition["tags"]
    prepared = {layer["id"] for layer in decomposition["layers"]}
    if set(tags) != prepared or len(set(tags.values())) != len(tags):
        raise ValueError("ambiguous prepared layer identities")
    roles = {region["id"]: region["role"] for region in graph["regions"]}
    if decomposition["graph"]["canvas"] != rig["canvas"] or graph["canvas"] != rig["canvas"]:
        raise ValueError("inconsistent rig canvas")
    by_layer = {}
    for mesh in rig["meshes"]:
        by_layer.setdefault(mesh["layerId"], []).append({
            "meshId": mesh["id"], "deformerId": mesh["deformerId"], "drawOrder": mesh["drawOrder"]})
    objects, elements = {}, {}
    for layer in rig["layers"]:
        lineage = layer.get("lineage")
        if not lineage:
            raise ValueError("missing rig layer lineage")
        if "preparedLayerId" in lineage:
            key = lineage["preparedLayerId"]
            if key not in tags:
                raise ValueError("unknown prepared layer identity")
            origin, name = "provider-tag", tags[key]
            if decomposition.get("garmentRecovery", {}).get("addedLayer") == key:
                origin = "semantic-parser"
        else:
            origin, name = "generated-recipe", lineage["generatedRecipe"]
        oid = _id("object", job["jobId"], origin, name)
        eid = _id("element", oid, lineage["fragment"])
        if eid in elements:
            raise ValueError("duplicate render fragment identity")
        objects[oid] = {"objectId": oid, "origin": origin, "name": name}
        bounds = layer["bounds"]
        x, y = bounds["x"], bounds["y"]
        elements[eid] = {
            "elementId": eid, "objectId": oid, "layerId": layer["id"], "role": roles[layer["regionId"]],
            "lineage": lineage, "texture": layer["rgba"], "canvasId": "rig",
            "bboxXYXY": [x, y, x + bounds["width"], y + bounds["height"]],
            "meshes": sorted(by_layer.get(layer["id"], []), key=lambda mesh: mesh["meshId"]),
        }
        if "registeredRgbMask" in layer:
            elements[eid]["registeredRgbMask"] = layer["registeredRgbMask"]
    manifest = {
        "kind": "PartsManifest", "schemaVersion": 1, "jobId": job["jobId"], "rigRevision": rig["revisionId"],
        "source": {"canvasId": "source", "path": "source.png", "size": list(source_size),
                   "sha256": job["input"]["primary"]["sha256"]},
        "work": {"canvasId": "work", "path": "decomposition/work.png", "size": list(work_size),
                 "sha256": request["stagedInputSha256"], "operation": "exif-transpose-rgba"},
        "rigCanvas": {"canvasId": "rig", **rig["canvas"], "registrationToWork": "unknown"},
        "coordinates": "top-left-pixel-edges-half-open", "pixelProvenance": "unknown",
        "objects": [objects[key] for key in sorted(objects)], "elements": [elements[key] for key in sorted(elements)],
    }
    if registered_digest is not None:
        rig_size = (rig["canvas"]["width"], rig["canvas"]["height"])
        manifest["schemaVersion"] = 2
        manifest["registration"] = raster_registration(source_size, work_size, rig_size, source_orientation,
                                                       request, registered_digest)
        manifest["rigCanvas"]["registrationToWork"] = "registration.rigToWork"
        if any("registeredRgbMask" in e for e in elements.values()):
            manifest["pixelProvenance"] = "masked RGB copied from registered work at crop offset; remaining pixels unknown"
    return manifest
