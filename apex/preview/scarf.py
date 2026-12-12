"""Build the abstract cloth impulse with the native RigIR physics and replay path."""

import math
from hashlib import sha256

from PIL import Image

from packages.runtime.replay import replay_frames


DAMPING = (("Niedrig", .04), ("Mittel", .12), ("Hoch", .20))
FPS = 30
CLIP = {
    "kind": "MotionClip", "schemaVersion": 1, "id": "cloth-impulse", "seed": 0, "durationMs": 4000,
    "initialState": {"physicsEnabled": True, "warmupMs": 0},
    "samples": [{"timeMs": time, "inputs": {"driveX": value}}
                for time, value in ((0, 0), (200, 0), (400, 1), (600, -1), (800, 0), (4000, 0))],
}


def cloth_rig(rig, drag):
    """Reuse the pilot's artwork; add a fixed collar edge and a freely bending tip."""
    rig = dict(rig, revisionId="pilot-cloth-1", meshes=[dict(mesh) for mesh in rig["meshes"]],
               parameters=[dict(id=axis, minimum=-1, default=0, maximum=1) for axis in ("driveX", "bend")],
               keyforms=[], physicsGroups=[{
                   "id": "cloth", "inputs": {"driveX": 1}, "outputs": {"bend": 1},
                   "pendulum": {"model": "pendulum", "length": 1, "mass": 1, "drag": drag,
                                "gravity": [0, -1], "wind": [0, 0], "pitchDriverId": None},
               }])
    for mesh in rig["meshes"]:
        is_scarf = mesh["id"] == "scarf"
        if is_scarf:
            left, top = mesh["vertices"][0]
            right, bottom = mesh["vertices"][2]
            collar = 112
            vertices = [[x, y] for y in (top, bottom) for x in (left, collar, right)]
            mesh.update(vertices=vertices, uvs=[[(x-left)/(right-left), (y-top)/(bottom-top)] for x, y in vertices],
                        triangles=[[0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4]])
        for value in (-1, 0, 1):
            points = mesh["vertices"]
            rig["keyforms"].append(dict(meshId=mesh["id"], coordinates={"driveX": value},
                                         positions=[[x - 18*value, y] for x, y in points]))
            if is_scarf:
                rig["keyforms"].append(dict(meshId="scarf", coordinates={"bend": value},
                                             positions=[[x, y + 32*value if x == left else y] for x, y in points]))
    return rig


def build_scarf(root, rig, assets, size):
    variants = []
    for variant, (label, drag) in enumerate(DAMPING):
        indices, unique, cells = [], {}, []
        for frame in replay_frames(cloth_rig(rig, drag), assets, CLIP, fps=FPS):
            image = frame.rendered.image
            digest = sha256(image.tobytes()).digest()
            if digest not in unique:
                unique[digest] = len(cells)
                cells.append(image)
            indices.append(unique[digest])
        columns = 8
        atlas = Image.new("RGBA", (columns * size, math.ceil(len(cells) / columns) * size))
        for index, cell in enumerate(cells):
            atlas.paste(cell, (index % columns * size, index // columns * size))
        filename = f"cloth-{variant}.webp"
        atlas.save(root / filename, lossless=True, method=4)
        variants.append(dict(label=label, atlas=filename, frames=indices))
    return dict(id="cloth", label="Halstuch nachschwingen", duration=CLIP["durationMs"],
                stopMs=CLIP["samples"][-2]["timeMs"], size=size,
                columns=columns, fps=FPS, variants=variants)
