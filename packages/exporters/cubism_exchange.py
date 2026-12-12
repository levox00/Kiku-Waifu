"""Export layered artwork and documented motion3 parameter curves from an APEX project."""

import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from packages.runtime.project import json_bytes, open_project
from packages.runtime.render import RigRenderer, read_layer
from packages.runtime.replay import MotionTimeline


def motion3(clip, parameters, *, fps=25):
    if type(fps) is not int or not 1 <= fps <= 1000:
        raise ValueError("frame rate must be an integer from 1 to 1000")
    timeline = MotionTimeline(clip, parameters)
    if not timeline.duration_ms:
        raise ValueError("motion3 export requires a positive duration")
    curves = []
    count = 0
    for ident, points in timeline.linear_tracks():
        time, value = points[0]
        segments = [time / 1000, value]
        for time, value in points[1:]:
            segments.extend([0, time / 1000, value])
        count += len(points) - 1
        curves.append({"Target": "Parameter", "Id": ident, "Segments": segments})
    if not curves:
        raise ValueError("motion3 export requires parameter curves")
    return {"Version": 3, "Meta": {"Duration": timeline.duration_ms / 1000, "Fps": fps, "Loop": False,
                                   "FadeInTime": 0, "FadeOutTime": 0, "AreBeziersRestricted": True,
                                   "CurveCount": len(curves), "TotalSegmentCount": count,
                                   "TotalPointCount": count + len(curves), "UserDataCount": 0, "TotalUserDataSize": 0},
            "Curves": curves, "UserData": []}


def _write_artwork(project, path):
    from psd_tools import PSDImage
    from psd_tools.api.layers import PixelLayer

    rig = project.rig
    renderer = RigRenderer(rig, project.assets)
    psd = PSDImage.frompil(Image.new("RGBA", renderer.size))
    composite = Image.new("RGBA", renderer.size)
    meshes = {m["id"]: m for m in rig["meshes"]}
    layers = {l["id"]: l for l in rig["layers"]}
    roles = {r["id"]: r["role"] for r in project.graph["regions"]}
    mapping = []
    for ident, plane in renderer.neutral_planes():
        source = layers[meshes[ident]["layerId"]]
        bounds = plane.getbbox()
        visible = bounds is not None
        if visible:
            composite.alpha_composite(plane)
            left, top = bounds[:2]
            pixels = plane.crop(bounds)
        else:
            # Keep alternate textures available to the artist even at zero rest opacity.
            pixels = read_layer(source, project.assets)
            left, top = source["bounds"]["x"], source["bounds"]["y"]
        name = f"{roles[source['regionId']]} {ident}"
        layer = PixelLayer.frompil(pixels, psd, name=name, left=left, top=top)
        # RGBA documents already carry the pixel alpha in the transparency channel.
        # psd-tools 1.14 also adds a duplicate user mask. Cubism expects flattened masks.
        if layer.has_mask():
            layer.remove_mask()
        layer.visible = visible
        mapping.append({"name": name, "meshId": ident, "layerId": source["id"], "visible": visible,
                        "left": left, "top": top, "width": pixels.width, "height": pixels.height})
    # PSD stores its merged preview matted against white. A negative layer count
    # identifies the fourth merged channel as transparency instead of a spot channel.
    alpha = composite.getchannel("A")
    matte = Image.new("RGB", renderer.size, "white")
    matte.paste(composite.convert("RGB"), mask=alpha)
    record = psd._record
    record.layer_and_mask_information.layer_info.layer_count = -len(psd)
    record.image_data.set_data([band.tobytes() for band in (*matte.split(), alpha)], record.header)
    with path.open("wb") as stream:
        record.write(stream)
    return mapping


def export_exchange(project_path, destination, *, clip=None):
    dest = Path(destination).absolute()
    if os.path.lexists(dest):
        raise FileExistsError(f"export destination already exists: {dest}")
    project = open_project(project_path)
    motion = motion3(project.clip if clip is None else clip, project.rig["parameters"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".apex-export-", dir=dest.parent) as temp:
        stage = Path(temp) / "exchange"
        stage.mkdir()
        psd = stage / "artwork.psd"
        layers = _write_artwork(project, psd)
        curves = stage / "animation.motion3.json"
        curves.write_bytes(json_bytes(motion))
        receipt = {"kind": "CubismExchange", "schemaVersion": 1, "rigRevision": project.rig["revisionId"],
                   "rigSha256": sha256(json_bytes(project.rig)).hexdigest(), "layers": layers,
                   "files": {p.name: sha256(p.read_bytes()).hexdigest() for p in (psd, curves)},
                   "emitted": ["neutral-artwork", "parameter-motion"],
                   "requiresModelAuthoring": ["editable-deformers", "mesh-keyforms", "physics", "compiled-model"]}
        (stage / "exchange.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        stage.rename(dest)
    return dest
