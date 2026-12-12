"""Default-pose visibility of actual RigIR render fragments."""

import json
from collections import Counter

import numpy as np
from PIL import Image

from packages.runtime.render import RigRenderer


MIXED = 2**32 - 1
DIRECTORY = "preview/visibility/"


def visibility_index(parts, parts_digest, neutral_digest):
    elements = []
    for label, element in enumerate(sorted(parts["elements"], key=lambda e: e["elementId"]), 1):
        ident = element["elementId"]
        elements.append({"elementId": ident, "label": label,
                         "colorRGB": list(bytes.fromhex(ident.removeprefix("element-")[:6])),
                         "coverage": f"{ident}.coverage.png", "contribution": f"{ident}.visible.png"})
    return {
        "kind": "PoseVisibility", "schemaVersion": 1, "rigRevision": parts["rigRevision"],
        "partsSha256": parts_digest, "neutralFrameSha256": neutral_digest, "pose": "parameter-defaults",
        "canvas": parts["rigCanvas"]["canvasId"], "size": [parts["rigCanvas"][k] for k in ("width", "height")],
        "ownerMap": "owners.npy", "ownerFormat": "uint32-le", "background": 0, "multipleContributors": MIXED,
        "overlay": "overlay.png", "maskFormat": "uint16-grayscale-png", "maskScale": 65535,
        "coverageMeaning": "union of posed mesh alpha after clipping and opacity, before other elements",
        "contributionMeaning": "sum of mesh alpha weighted by transmission of every mesh in front",
        "amodalShape": "unknown", "sourcePixelProvenance": "unknown", "elements": elements,
    }


def visibility_files(index):
    names = {"index.json", index["ownerMap"], index["overlay"]}
    for element in index["elements"]:
        names.update((element["coverage"], element["contribution"]))
    return {DIRECTORY + name for name in names}


def _measure(size, planes, mesh_labels, labels, save_masks):
    """Consume native front-to-back planes. Release each element after its last mesh."""
    shape = size[1], size[0]
    owners = np.zeros(shape, dtype="<u4")
    transmission = np.ones(shape, dtype=np.float64)
    unblocked = np.ones(shape, dtype=bool)
    remaining = Counter(mesh_labels.values())
    partial = {}
    empty = np.zeros(shape, dtype=np.float64)
    for label in labels:
        if label not in remaining:
            save_masks(label, empty, empty)
    for mesh_id, plane in planes:
        label = mesh_labels[mesh_id]
        alpha = np.asarray(plane.getchannel("A"), dtype=np.float64) / 255
        visible = unblocked & (alpha > 0)
        mixed = visible & (owners != 0) & (owners != label)
        owners[visible & (owners == 0)] = label
        owners[mixed] = MIXED
        contribution = alpha * transmission
        if label in partial:
            coverage, total = partial.pop(label)
            coverage += alpha * (1 - coverage)
            total += contribution
        else:
            coverage, total = alpha.copy(), contribution
        remaining[label] -= 1
        if remaining[label]:
            partial[label] = coverage, total
        else:
            save_masks(label, coverage, total)
        transmission *= 1 - alpha
        unblocked &= alpha < 1
    if any(remaining.values()):
        raise ValueError("renderer omitted a bound mesh")
    return owners


def write_visibility(directory, rig, assets, parts, index, neutral_path):
    directory.mkdir()
    entries = {row["label"]: row for row in index["elements"]}
    labels = {row["elementId"]: row["label"] for row in entries.values()}
    mesh_labels = {m["meshId"]: labels[e["elementId"]] for e in parts["elements"] for m in e["meshes"]}
    renderer = RigRenderer(rig, assets)

    def save_masks(label, coverage, contribution):
        for key, values in (("coverage", coverage), ("contribution", contribution)):
            samples = np.rint(np.clip(values, 0, 1) * 65535).astype("uint16")
            Image.fromarray(samples).save(directory / entries[label][key])

    owners = _measure(renderer.size, renderer.neutral_planes(front_first=True), mesh_labels, entries, save_masks)
    np.save(directory / index["ownerMap"], owners, allow_pickle=False)
    # Display colors are separate from the machine IDs. Magenta marks mixed contributions.
    palette = np.zeros((len(entries) + 2, 4), dtype=np.uint8)
    for label, entry in entries.items():
        palette[label] = [*entry["colorRGB"], 165]
    palette[-1] = [255, 0, 200, 190]
    colors = palette[np.where(owners == MIXED, len(entries) + 1, owners)]
    with Image.open(neutral_path) as image:
        overlay = Image.alpha_composite(image.convert("RGBA"), Image.fromarray(colors))
        overlay.save(directory / index["overlay"])
    (directory / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
