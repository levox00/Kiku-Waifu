"""Versioned APEX wire contracts shared by generation and its consumers."""

import json
from functools import cache
from graphlib import CycleError, TopologicalSorter
from math import isfinite, ulp
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry


CONTRACT_KINDS = ("JobConfig", "CharacterGraph", "LayerAsset", "RigIR", "MotionClip", "CapabilitySpec")
SCHEMA_VERSION = 1
SCHEMA_PATH = Path(__file__).with_name(f"contracts.v{SCHEMA_VERSION}.json")


class ContractError(ValueError):
    def __init__(self, path, message):
        self.path = _pointer(path)
        super().__init__(f"{self.path}: {message}")


def _pointer(path):
    return "#" + "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in path)


def _check_json(value):
    pending = [((), value, False)]
    ancestors = set()
    while pending:
        path, item, leaving = pending.pop()
        if leaving:
            ancestors.remove(id(item))
        elif isinstance(item, (dict, list)):
            if id(item) in ancestors:
                raise ContractError(path, "expected acyclic JSON data")
            ancestors.add(id(item))
            pending.append((path, item, True))
            children = item.items() if isinstance(item, dict) else enumerate(item)
            for key, child in children:
                if isinstance(item, dict) and not isinstance(key, str):
                    raise ContractError(path, "JSON object keys must be strings")
                pending.append(((*path, key), child, False))
        elif isinstance(item, float) and not isfinite(item):
            raise ContractError(path, "expected a finite number")
        elif type(item) is int and abs(item) > 2**53 - 1:
            raise ContractError(path, "integer exceeds the range shared by Python and JavaScript")
        elif not isinstance(item, (str, bool, int, float, type(None))):
            raise ContractError(path, "expected a JSON value")


@cache
def _validators():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return {
        kind: Draft202012Validator(
            {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{kind}"},
            registry=Registry(),
        )
        for kind in CONTRACT_KINDS
    }


def _index(rows, path):
    by_id = {}
    for index, row in enumerate(rows):
        ident = row["id"]
        if ident in by_id:
            raise ContractError((*path, index, "id"), f"duplicate ID {ident!r}")
        by_id[ident] = row
    return by_id


def _reference(ident, allowed, path):
    if ident not in allowed:
        raise ContractError(path, f"unknown ID {ident!r}")


def _acyclic(edges, path):
    try:
        TopologicalSorter(edges).prepare()
    except CycleError as error:
        cycle = " → ".join(error.args[1])
        raise ContractError(path, f"cycle in ID links: {cycle}") from error


def _parents(rows, path):
    by_id = _index(rows, path)
    edges = {}
    for index, row in enumerate(rows):
        parent = row.get("parentId")
        if parent is not None:
            _reference(parent, by_id, (*path, index, "parentId"))
            edges[row["id"]] = (parent,)
    _acyclic(edges, path)
    return by_id


def _ranges(rows, path):
    by_id = _index(rows, path)
    for index, row in enumerate(rows):
        if not row["minimum"] <= row["default"] <= row["maximum"]:
            raise ContractError((*path, index, "default"), "expected minimum ≤ default ≤ maximum")
    return by_id


def _parameter_links(values, parameters, path, *, check_range=False):
    for ident, value in values.items():
        _reference(ident, parameters, (*path, ident))
        parameter = parameters[ident]
        if check_range and not parameter["minimum"] <= value <= parameter["maximum"]:
            raise ContractError((*path, ident), "value is outside the parameter range")


def _job_config(job):
    _index(job["capabilities"], ("capabilities",))
    primary = job["input"]["primary"]
    used = {primary["assetId"]}
    for index, image in enumerate(job["input"]["references"]):
        if image["assetId"] in used:
            raise ContractError(("input", "references", index, "assetId"), "image asset ID is already bound")
        used.add(image["assetId"])


def _layer_asset(layer, path=()):
    if layer.get("parentId") == layer["id"]:
        raise ContractError((*path,"parentId"), "a layer cannot parent itself")
    if "uncroppedBounds" in layer:
        outer, inner = layer["uncroppedBounds"], layer["bounds"]
        for axis, extent in (("x","width"), ("y","height")):
            if not 0 <= inner[axis] - outer[axis] <= outer[extent] - inner[extent]:
                raise ContractError((*path,"bounds"), "texture crop must lie inside its uncropped bounds")


def _signed_area(vertices, indices):
    a, b, c = (vertices[int(index)] for index in indices)
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _area_roundoff(vertices, indices):
    # A collapsed key can pick up an ULP-scale signed area after coordinate conversion.
    a, b, c = (vertices[index] for index in indices)
    coordinate_ulp = max(ulp(value) for point in (a, b, c) for value in point)
    edge_length = sum(abs(point[axis] - a[axis]) for point in (b, c) for axis in (0, 1))
    return 8 * coordinate_ulp * (edge_length + coordinate_ulp)


def _mesh_triangles(mesh, path):
    vertices = mesh["vertices"]
    if len(vertices) != len(mesh["uvs"]):
        raise ContractError((*path, "uvs"), "expected one UV per vertex")
    triangles = set()
    face_areas = []
    for index, triangle in enumerate(mesh["triangles"]):
        triangle_path = (*path, "triangles", index)
        identity = tuple(sorted(triangle))
        if len(set(triangle)) != 3 or max(triangle) >= len(vertices):
            raise ContractError(triangle_path, "triangle must address three distinct, existing vertices")
        if identity in triangles:
            raise ContractError(triangle_path, "duplicate triangle")
        area = _signed_area(vertices, triangle)
        if area == 0:
            raise ContractError(triangle_path, "neutral triangle has zero area")
        face_areas.append(area)
        triangles.add(identity)
    return face_areas


def _rig_ir(rig):
    layers = _parents(rig["layers"], ("layers",))
    for index, layer in enumerate(rig["layers"]):
        _layer_asset(layer, ("layers", index))
    deformers = _parents(rig["deformers"], ("deformers",))
    for index, deformer in enumerate(rig["deformers"]):
        grid = deformer.get("grid")
        if grid is not None:
            path = ("deformers", index, "grid")
            if deformer["type"] != "warp":
                raise ContractError(path, "only warp deformers can have a grid")
            if len(grid["points"]) != grid["rows"] * grid["columns"]:
                raise ContractError((*path, "points"), "grid point count differs from dimensions")
    parameters = _ranges(rig["parameters"], ("parameters",))
    meshes = _index(rig["meshes"], ("meshes",))
    mask_links = {}
    face_areas = {}
    for index, mesh in enumerate(rig["meshes"]):
        path = ("meshes", index)
        _reference(mesh["layerId"], layers, (*path, "layerId"))
        if mesh.get("deformerId") is not None:
            _reference(mesh["deformerId"], deformers, (*path, "deformerId"))
        masks = mesh.get("maskMeshIds", [])
        for mask_index, mask in enumerate(masks):
            _reference(mask, meshes, (*path, "maskMeshIds", mask_index))
        mask_links[mesh["id"]] = masks
        face_areas[mesh["id"]] = _mesh_triangles(mesh, path)
    _acyclic(mask_links, ("meshes",))

    keyforms = set()
    for index, keyform in enumerate(rig["keyforms"]):
        path = ("keyforms", index)
        ident = keyform["meshId"]
        _reference(ident, meshes, (*path, "meshId"))
        _parameter_links(keyform["coordinates"], parameters, (*path, "coordinates"), check_range=True)
        signature = ident, tuple(sorted(keyform["coordinates"].items()))
        if signature in keyforms:
            raise ContractError((*path, "coordinates"), "duplicate coordinates for this mesh")
        keyforms.add(signature)
        mesh = meshes[ident]
        positions = keyform["positions"]
        if len(positions) != len(mesh["vertices"]):
            raise ContractError((*path, "positions"), "keyform vertex count differs from neutral topology")
        for face, triangle in enumerate(mesh["triangles"]):
            area = _signed_area(positions, triangle)
            if area * face_areas[ident][face] < 0 and abs(area) > _area_roundoff(positions, triangle):
                raise ContractError((*path, "positions"), f"keyform inverts triangle {face}")

    keyforms = set()
    for index, keyform in enumerate(rig.get("deformerKeyforms", [])):
        path = ("deformerKeyforms", index)
        ident = keyform["deformerId"]
        _reference(ident, deformers, (*path, "deformerId"))
        _parameter_links(keyform["coordinates"], parameters, (*path, "coordinates"), check_range=True)
        signature = ident, tuple(sorted(keyform["coordinates"].items()))
        if signature in keyforms:
            raise ContractError((*path, "coordinates"), "duplicate coordinates for this deformer")
        keyforms.add(signature)
        deformer = deformers[ident]
        grid = deformer.get("grid")
        if deformer["type"] == "warp" and grid is None:
            raise ContractError((*path, "deformerId"), "keyed warp requires a neutral grid")
        point_count = len(grid["points"]) if grid else 1
        if len(keyform["positions"]) != point_count:
            raise ContractError((*path, "positions"), "keyform point count differs from deformer")

    expressions = rig.get("expressions", [])
    _index(expressions, ("expressions",))
    for index, expression in enumerate(expressions):
        _parameter_links(expression["values"], parameters, ("expressions", index, "values"),
                         check_range=expression["operation"] == "overwrite")
    physics = rig.get("physicsGroups", [])
    _index(physics, ("physicsGroups",))
    for index, group in enumerate(physics):
        for field in ("inputs", "outputs"):
            _parameter_links(group[field], parameters, ("physicsGroups", index, field))
        if "pendulum" in group and group["pendulum"]["pitchDriverId"] is not None:
            _reference(group["pendulum"]["pitchDriverId"], group["inputs"],
                       ("physicsGroups", index, "pendulum", "pitchDriverId"))


def _motion_clip(clip):
    previous = -1
    for index, sample in enumerate(clip["samples"]):
        timestamp = sample["timeMs"]
        if not previous < timestamp <= clip["durationMs"]:
            raise ContractError(("samples", index, "timeMs"), "timestamps must strictly increase within clip duration")
        previous = timestamp


def _capability_spec(capability):
    ident = capability["id"]
    dependencies = set(capability["dependencies"])
    conflicts = set(capability["conflicts"])
    if ident in dependencies | conflicts:
        raise ContractError(("id",), "a capability cannot depend on or conflict with itself")
    if dependencies & conflicts:
        raise ContractError(("conflicts",), "the same capability is required and excluded")
    _ranges(capability["controls"], ("controls",))


_SEMANTIC_CHECKS = {
    "JobConfig": _job_config,
    "CharacterGraph": lambda graph: _parents(graph["regions"], ("regions",)),
    "LayerAsset": _layer_asset,
    "RigIR": _rig_ir,
    "MotionClip": _motion_clip,
    "CapabilitySpec": _capability_spec,
}


def validate(document, *, expected_kind=None):
    """Return the original document after checking its kind, version and invariants."""
    _check_json(document)
    if not isinstance(document, dict):
        raise ContractError((), "expected a contract object")
    kind = document.get("kind")
    if kind not in CONTRACT_KINDS or expected_kind is not None and kind != expected_kind:
        raise ContractError(("kind",), f"expected {expected_kind or 'a known APEX contract kind'}")
    error = next(_validators()[kind].iter_errors(document), None)
    if error is not None:
        raise ContractError(error.absolute_path, error.message)
    _SEMANTIC_CHECKS[kind](document)
    return document


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError((), f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def load_contract(path, *, expected_kind=None):
    """Read and validate a JSON file without resolving asset IDs or opening images."""
    with Path(path).open(encoding="utf-8-sig") as stream:
        document = json.load(stream, object_pairs_hook=_unique_pairs)
    return validate(document, expected_kind=expected_kind)
