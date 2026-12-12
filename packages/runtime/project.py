"""Reopen an APEX native project using its versioned artifact inventory."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image
import numpy as np
from packages.runtime.parts import parts_manifest
from packages.runtime.registration import REGISTERED_WORK
from packages.runtime.visibility import DIRECTORY, visibility_files, visibility_index
from packages.schemas import validate


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


@dataclass(frozen=True)
class NativeProject:
    job: dict
    rig: dict
    assets: dict[str, bytes]
    clip: dict
    graph: dict | None = None
    parts: dict | None = None
    visibility: dict | None = None
    preview_trace: dict | None = None
    directory: Path | None = None


STAGES = ("input", "decompose", "rig", "preview")
REQUIRED = {
    "input": {"source.png", "job.json"},
    "decompose": {"decomposition/layers.json", "decomposition/request.json", "decomposition/provider-result.json"},
    "rig": {"rig.json", "character.json"},
    "preview": {"clip.json", "preview.gif", "preview/trace.json"},
}
EXTRA_FILES = {
    "decompose": r"decomposition/semantic-[0-9]+\.png",
    "rig": r"textures/[a-f0-9]{64}\.png",
    "preview": r"preview/frames/[0-9]{6}\.png",
}


def open_project(project):
    manifest_path = Path(project)
    if manifest_path.is_dir():
        manifest_path = manifest_path / "avatar.apex"
    root = manifest_path.parent.resolve(strict=True)
    manifest = json.loads(manifest_path.read_bytes())
    version = manifest.get("schemaVersion")
    if (manifest.get("kind"), manifest.get("target")) != ("NativeProject", "native") or type(version) is not int or version not in (1, 2, 3, 4):
        raise ValueError("unsupported native project format")
    stages = manifest["stages"]
    if [stage["id"] for stage in stages] != list(STAGES):
        raise ValueError("incomplete or unordered project stages")
    dependencies = {}
    documents, textures = {}, {}
    sizes = {}
    registered_png = None
    orientation = 1
    for stage in stages:
        ident = stage["id"]
        required = REQUIRED[ident]
        extra = EXTRA_FILES.get(ident, r"(?!)")
        if version >= 2 and ident == "rig":
            required = required | {"parts.json"}
        if version >= 2 and ident == "decompose":
            required = required | {"decomposition/work.png"}
            if version >= 4:
                required = required | {REGISTERED_WORK}
                extra += r"|decomposition/garment-classes\.png"
        if version >= 3 and ident == "preview":
            required = required | {DIRECTORY + name for name in ("index.json", "owners.npy", "overlay.png")}
            extra += r"|preview/visibility/element-[0-9a-f]{64}\.(coverage|visible)\.png"
        if stage["dependsOn"] != dependencies or stage["status"] != "complete" or stage["version"] != 1:
            raise ValueError(f"stage dependency mismatch: {stage['id']}")
        if not required <= stage["outputs"].keys():
            raise ValueError(f"incomplete {ident} stage")
        for name, digest in stage["outputs"].items():
            if name not in required and not re.fullmatch(extra, name):
                raise ValueError(f"invalid project artifact path: {name!r}")
            path = (root / name).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError(f"project artifact outside package: {name!r}")
            data = path.read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError(f"project artifact digest mismatch: {name}")
            if name in required and name.endswith(".json"):
                documents[name] = json.loads(data)
            elif version >= 2 and name in ("source.png", "decomposition/work.png", REGISTERED_WORK):
                with Image.open(BytesIO(data)) as raster:
                    sizes[name] = raster.size
                    if version >= 4 and name == "source.png":
                        raster.load()
                        orientation = raster.getexif().get(274, 1)
                    if name == REGISTERED_WORK and (raster.format != "PNG" or raster.mode != "RGBA" or raster.n_frames != 1):
                        raise ValueError("invalid registered work raster")
                    if name == REGISTERED_WORK:
                        registered_png = data
            elif name.startswith("textures/"):
                textures[name] = data
        dependencies = {stage["id"]: sha256(json_bytes(stage)).hexdigest()}
    if dependencies != manifest["stageHead"]:
        raise ValueError("invalid final stage digest")
    job = validate(documents["job.json"], expected_kind="JobConfig")
    rig = validate(documents["rig.json"], expected_kind="RigIR")
    graph = validate(documents["character.json"], expected_kind="CharacterGraph")
    clip = validate(documents["clip.json"], expected_kind="MotionClip")
    layers = documents["decomposition/layers.json"]
    repair = layers.get("garmentRecovery", {})
    if repair.get("classesSha256") != stages[1]["outputs"].get("decomposition/garment-classes.png"):
        raise ValueError("garment parser evidence differs from the decomposition handoff")
    validate(layers["graph"], expected_kind="CharacterGraph")
    if (documents["decomposition/provider-result.json"]["status"] != "ready" or
            documents["decomposition/request.json"]["inputSha256"] != job["input"]["primary"]["sha256"] or
            layers["graph"]["id"] != job["jobId"]):
        raise ValueError("provider handoff differs from the project job")
    for layer in layers["layers"]:
        validate(layer, expected_kind="LayerAsset")
        for field in ("rgba", "mask"):
            if field in layer:
                image = layer[field]
                if stages[1]["outputs"].get(f"decomposition/{image['assetId']}.png") != image["sha256"]:
                    raise ValueError("missing or inconsistent prepared layer")
    if (job["jobId"] != rig["id"] or graph["id"] != rig["id"] or
            manifest["revisionId"] != rig["revisionId"] or manifest["jobId"] != job["jobId"] or
            stages[0]["outputs"].get("source.png") != job["input"]["primary"]["sha256"]):
        raise ValueError("project input, job or rig revision mismatch")
    assets = {}
    for layer in rig["layers"]:
        for field in ("rgba", "mask", "registeredRgbMask"):
            if field in layer:
                binding = layer[field]
                name = f"textures/{binding['sha256']}.png"
                if stages[2]["outputs"].get(name) != binding["sha256"]:
                    raise ValueError(f"missing bound rig texture: {name}")
                assets[binding["assetId"]] = textures[name]
    bound = [layer for layer in rig["layers"] if "registeredRgbMask" in layer]
    if bound:
        if registered_png is None:
            raise ValueError("RGB transfer masks require a registered input")
        with Image.open(BytesIO(registered_png)) as image:
            registered = np.array(image)
        for layer in bound:
            _check_transferred_rgb(layer, assets, registered)
    trace = documents["preview/trace.json"]
    if (trace["rig"]["sha256"] != sha256(json_bytes(rig)).hexdigest() or
            trace["clip"]["sha256"] != sha256(json_bytes(clip)).hexdigest() or not trace["frames"] or
            any(stages[3]["outputs"].get("preview/" + f["file"]) != f["sha256"] for f in trace["frames"])):
        raise ValueError("preview frames or inputs are inconsistent with the project")
    parts = documents.get("parts.json")
    if version >= 2:
        request = documents["decomposition/request.json"]
        if stages[1]["outputs"]["decomposition/work.png"] != request["stagedInputSha256"]:
            raise ValueError("provider work image digest mismatch")
        if version >= 4 and sizes[REGISTERED_WORK] != (request["resolution"],) * 2:
            raise ValueError("registered work raster dimensions differ from provider input")
        expected = parts_manifest(job, rig, graph, layers, request, sizes["source.png"], sizes["decomposition/work.png"],
                                  source_orientation=orientation, registered_digest=stages[1]["outputs"].get(REGISTERED_WORK))
        if json_bytes(expected) != json_bytes(parts):
            raise ValueError("parts inventory differs from the stage artifacts")
    visibility = documents.get(DIRECTORY + "index.json")
    if version >= 3:
        expected = visibility_index(parts, stages[2]["outputs"]["parts.json"], trace["frames"][0]["sha256"])
        files = {path for path in stages[3]["outputs"] if path.startswith(DIRECTORY)}
        if json_bytes(expected) != json_bytes(visibility) or files != visibility_files(expected):
            raise ValueError("neutral visibility differs from the parts inventory or preview")
    return NativeProject(job, rig, assets, clip, graph, parts, visibility, trace, root)


def _check_transferred_rgb(layer, assets, registered):
    bounds = layer["bounds"]
    with Image.open(BytesIO(assets[layer["registeredRgbMask"]["assetId"]])) as mask:
        if mask.format != "PNG" or mask.mode != "1" or mask.size != (bounds["width"], bounds["height"]):
            raise ValueError("invalid registered RGB transfer mask")
        ys, xs = np.nonzero(np.asarray(mask))
    ry, rx = ys + bounds["y"], xs + bounds["x"]
    if not len(xs) or rx.min() < 0 or ry.min() < 0 or rx.max() >= registered.shape[1] or ry.max() >= registered.shape[0]:
        raise ValueError("RGB transfer mask outside registered image")
    with Image.open(BytesIO(assets[layer["rgba"]["assetId"]])) as texture:
        if texture.mode != "RGBA" or texture.size != (bounds["width"], bounds["height"]):
            raise ValueError("invalid registered RGB texture")
        actual = np.asarray(texture)[ys, xs]
    expected = registered[ry, rx]
    if np.any(expected[:, 3] != 255) or not np.array_equal(actual, expected):
        raise ValueError("texture differs from registered opaque pixels under its transfer mask")
