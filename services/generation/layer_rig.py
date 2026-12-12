"""Adapt explicit prepared layers to the shared APEX rig and its texture bytes."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from math import ceil, floor
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from PIL import Image

from packages.runtime.render import read_layer
from packages.schemas import validate
from services.generation.eye_yaw import project_far_eye
from services.generation.hair_pitch import orient_pitch
from services.generation.head_pitch import anchor_head_pitch


@dataclass(frozen=True)
class GeneratedRig:
    graph: dict
    rig: dict
    assets: dict[str, bytes]


def build_layer_rig(graph, layers, assets, *, revision_id):
    """Run the pinned image2live2d prepared-layer pipeline on verified image bytes."""
    validate(graph, expected_kind="CharacterGraph")
    layers = list(layers)
    if not layers:
        raise ValueError("at least one prepared layer is required")
    for layer in layers:
        validate(layer, expected_kind="LayerAsset")
    layer_ids = {layer["id"] for layer in layers}
    if len(layer_ids) != len(layers):
        raise ValueError("duplicate prepared layer ID")
    for layer in layers:
        parent = layer.get("parentId")
        if parent is not None and parent not in layer_ids:
            raise ValueError(f"unknown parent {parent!r} for layer {layer['id']!r}")
    expected_assets = {layer[key]["assetId"] for layer in layers for key in ("rgba", "mask") if key in layer}
    if set(assets) != expected_assets:
        raise ValueError("assets must match the prepared layer and mask bindings")

    from image2live2d.core.types import Layer, LayerStack
    from image2live2d.irr.schema import SemanticRole
    from image2live2d.pipeline import rig_from_stack

    graph = deepcopy(graph)
    regions = {region["id"]: region for region in graph["regions"]}
    width, height = graph["canvas"]["width"], graph["canvas"]["height"]
    with TemporaryDirectory(prefix="apex-layer-rig-") as directory:
        root = Path(directory).resolve()
        stack = LayerStack(canvas_width=width, canvas_height=height)
        originals = {}
        for index, layer in enumerate(layers):
            region = regions.get(layer["regionId"])
            if region is None:
                raise ValueError(f"unknown region for layer {layer['id']!r}")
            try:
                role = SemanticRole(region["role"])
            except ValueError as error:
                raise ValueError(f"unsupported region role {region['role']!r}") from error
            image = read_layer(layer, assets)
            canvas = Image.new("RGBA", (width, height))
            canvas.paste(image, (layer["bounds"]["x"], layer["bounds"]["y"]))
            if canvas.getchannel("A").getbbox() is None:
                raise ValueError(f"layer {layer['id']!r} has no visible pixels on the canvas")
            ident = f"input-{index:04d}"
            path = root / f"{ident}.png"
            canvas.save(path)
            originals[ident] = (layer, sha256(path.read_bytes()).hexdigest())
            stack.layers.append(Layer(ident, role, path, index, width, height))

        from services.generation.faint_mouth import add_faint_mouth
        cavity_id = add_faint_mouth(stack)
        source = rig_from_stack(stack, name=graph["id"])
        if cavity_id is not None:
            mouth = next(p for p in source.parameters if p.id == "ParamMouthOpenY")
            for key in mouth.keyforms:
                # A collapsed triangle can become visible again under a second warp.
                key.opacity_overrides[cavity_id] = float(key.value)
        rig, output = _convert(source, stack, graph, regions, originals, root, revision_id)
        orient_pitch(rig, graph, output)
        anchor_head_pitch(rig, graph, output)
        project_far_eye(rig, graph, output)
    return GeneratedRig(validate(graph), validate(rig), output)


def _convert(source, stack, graph, regions, originals, root, revision_id):
    width, height = stack.canvas_width, stack.canvas_height

    def canvas_point(point):
        return [point[0] * width, (1 - point[1]) * height]

    def offset_points(points, offsets):
        if offsets is None:
            return points
        return [[x + dx * width, y - dy * height] for (x, y), (dx, dy) in zip(points, offsets, strict=True)]

    texture_by_id = {texture.id: texture for texture in source.textures}
    source_layer_by_id = {layer.id: layer for layer in stack.layers}
    layer_ids = {part.id: f"layer-{i:04d}" for i, part in enumerate(source.parts)}
    original_ids = {originals[pid][0]["id"]: layer_id for pid, layer_id in layer_ids.items() if pid in originals}
    output_layers, output_assets = [], {}
    part_uvs = {}
    for mesh in source.meshes:
        part_uvs.setdefault(mesh.part_id, []).extend(mesh.uvs)
    crops = {}
    for part in source.parts:
        layer_id = layer_ids[part.id]
        texture = texture_by_id[part.texture_id]
        path = (root / texture.path).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError(f"generated texture {texture.id!r} is outside the stage directory")
        png = path.read_bytes()
        digest = sha256(png).hexdigest()
        original, original_digest = originals.get(part.id, (None, None))
        region_id = original["regionId"] if original else None
        if region_id is None or regions[region_id]["role"] != part.semantic_role.value:
            region_id = f"generated-{layer_id}"
            while region_id in regions:
                region_id += "-g"
            region = {"id": region_id, "role": part.semantic_role.value, "confidence": 0}
            regions[region_id] = region
            graph["regions"].append(region)
        source_layer = source_layer_by_id[part.id]
        x, y, _, _ = source_layer.bbox
        layer = {
            "kind": "LayerAsset", "schemaVersion": 1, "id": layer_id, "regionId": region_id,
            "rgba": {"assetId": layer_id, "sha256": digest},
            "lineage": _lineage(part.id, source_layer.texture_path.stem, originals),
            "bounds": {"x": round(x * width), "y": round(y * height), "width": texture.width, "height": texture.height},
            "provenance": (deepcopy(original["provenance"]) if digest == original_digest
                           else {"origin": "reconstructed", "confidence": 0}),
        }
        if original and original.get("parentId") is not None:
            parent_id = original_ids.get(original["parentId"])
            if parent_id is None:
                raise ValueError(f"rigging omitted parent layer {original['parentId']!r}")
            layer["parentId"] = parent_id
        image = read_layer(layer, {layer_id: png})
        box = _texture_box(image, part_uvs.get(part.id, []))
        left, top, right, bottom = box
        if box != (0, 0, image.width, image.height):
            cropped = image.crop(box)
            buffer = BytesIO()
            cropped.save(buffer, format="PNG")
            png = buffer.getvalue()
            layer["rgba"]["sha256"] = sha256(png).hexdigest()
            bounds = layer["bounds"]
            layer["uncroppedBounds"] = bounds.copy()
            bounds.update(x=bounds["x"] + left, y=bounds["y"] + top,
                          width=cropped.width, height=cropped.height)
        crops[part.id] = (left, top, right - left, bottom - top, image.width, image.height)
        output_layers.append(layer)
        output_assets[layer_id] = png

    parts = {part.id: part for part in source.parts}
    meshes = {
        mesh.part_id: {
            "id": f"mesh-{index:04d}", "layerId": layer_ids[mesh.part_id],
            "deformerId": parts[mesh.part_id].parent_deformer,
            "drawOrder": parts[mesh.part_id].draw_order, "opacity": parts[mesh.part_id].opacity,
            "vertices": [canvas_point(vertex) for vertex in mesh.vertices],
            "uvs": _crop_uvs(mesh.uvs, crops[mesh.part_id]),
            "triangles": [list(face) for face in mesh.triangles],
        }
        for index, mesh in enumerate(source.meshes)
    }
    deformers = {}
    for node in source.deformers:
        deformer = {"id": node.id, "parentId": node.parent, "type": node.type.value}
        if node.grid_vertices is None:
            deformer["pivot"] = canvas_point(node.pivot)
        else:
            points = [canvas_point(point) for point in node.grid_vertices]
            deformer["grid"] = {"rows": node.grid_rows, "columns": node.grid_cols, "points": points}
            # APEX's required warp reference point is the neutral lattice centre.
            deformer["pivot"] = [(a + b) / 2 for a, b in zip(points[0], points[-1], strict=True)]
        deformers[node.id] = deformer

    parameters, mesh_keys, deformer_keys = [], [], []
    for parameter in source.parameters:
        parameters.append({"id": parameter.id, "minimum": parameter.min, "maximum": parameter.max,
                           "default": parameter.default, "type": "normal"})
        mesh_targets = sorted({pid for key in parameter.keyforms for pid in key.mesh_offsets | key.opacity_overrides})
        node_targets = sorted({nid for key in parameter.keyforms for nid in key.deformer_offsets})
        for key in parameter.keyforms:
            coordinates = {parameter.id: key.value}
            for pid in mesh_targets:
                mesh = meshes[pid]
                projected = {"meshId": mesh["id"], "coordinates": coordinates,
                             "positions": offset_points(mesh["vertices"], key.mesh_offsets.get(pid))}
                if pid in key.opacity_overrides:
                    projected["opacity"] = key.opacity_overrides[pid]
                mesh_keys.append(projected)
            for nid in node_targets:
                node = deformers[nid]
                rest = node["grid"]["points"] if "grid" in node else [node["pivot"]]
                deformer_keys.append({"deformerId": nid, "coordinates": coordinates,
                                      "positions": offset_points(rest, key.deformer_offsets.get(nid))})

    physics = [{
        "id": group.id, "inputs": dict.fromkeys(group.all_drivers(), 1), "outputs": {group.output_param: 1},
        "pendulum": {
            "model": group.model.value, "mass": group.mass, "drag": group.drag, "length": group.length,
            "gravity": list(group.gravity), "wind": list(group.wind),
            "pitchDriverId": "ParamAngleY" if group.pitch_angle and "ParamAngleY" in group.all_drivers() else None,
        },
    } for group in source.physics]
    return {
        "kind": "RigIR", "schemaVersion": 1, "id": graph["id"], "revisionId": revision_id,
        "canvas": graph["canvas"], "layers": output_layers, "meshes": list(meshes.values()),
        "deformers": list(deformers.values()), "parameters": parameters, "keyforms": mesh_keys,
        "deformerKeyforms": deformer_keys, "physicsGroups": physics,
    }, output_assets


def _lineage(part_id, texture_stem, originals):
    # Splitting in the pinned rigger retains the parent's texture path.
    # Its generated IDs can contain a draw-order prefix that changes on reorder.
    if part_id == texture_stem:
        fragment = "whole"
    elif texture_stem in originals and part_id.startswith(texture_stem + "_"):
        fragment = part_id[len(texture_stem) + 1:]
    else:
        fragment = re.sub(r"^[0-9]+_", "", part_id)
    if texture_stem in originals:
        return {"preparedLayerId": originals[texture_stem][0]["id"], "fragment": fragment}
    recipe = re.sub(r"^[0-9]+_", "", texture_stem)
    return {"generatedRecipe": recipe, "fragment": fragment}


def _texture_box(image, uvs):
    # Keep even hidden RGB, plus the footprint addressed by every triangle.
    content = image.getbbox(alpha_only=False)
    if content is None:
        return (0, 0, image.width, image.height)
    left, top, right, bottom = content
    for u, v in uvs:
        x, y = u * image.width, v * image.height
        left, right = min(left, floor(x)), max(right, ceil(x))
        top, bottom = min(top, floor(y)), max(bottom, ceil(y))
    # Leave a texel for linear filtering when exporting the mesh.
    return (max(0, left - 1), max(0, top - 1),
            min(image.width, right + 1), min(image.height, bottom + 1))


def _crop_uvs(uvs, crop):
    left, top, width, height, original_width, original_height = crop
    return [[(u * original_width - left) / width, (v * original_height - top) / height]
            for u, v in uvs]
