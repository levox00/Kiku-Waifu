"""Rebuild the offline preview atlases from an authored shape rig with the native runtime."""

import json
import math
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from packages.runtime.render import RigRenderer
from packages.runtime.replay import MotionTimeline
from apex.preview.scarf import build_scarf


ROOT = Path(__file__).parent
SIZE = 320
INK = "#263b42"
MINT = "#a9e3be"
CREAM = "#fff1c8"
ORANGE = "#fa975d"


def shape_layers():
    """Draw each moving piece independently, in back-to-front order."""
    for name in ("body", "scarf", "antenna", "shell", "visor", "eyes", "mouth", "ear"):
        image = Image.new("RGBA", (SIZE, SIZE))
        draw = ImageDraw.Draw(image)
        if name == "body":
            draw.rounded_rectangle((94, 212, 226, 287), 34, fill=INK)
            draw.rounded_rectangle((100, 217, 220, 280), 29, fill=MINT)
            draw.rounded_rectangle((119, 239, 201, 269), 12, fill="#7db49b")
            draw.rounded_rectangle((129, 247, 158, 255), 3, fill=INK)
            draw.ellipse((177, 248, 185, 256), fill=CREAM)
        elif name == "scarf":
            draw.polygon([(143, 211), (105, 212), (65, 242), (91, 242), (91, 253)], fill=ORANGE)
            draw.rounded_rectangle((112, 199, 205, 228), 13, fill=ORANGE)
        elif name == "antenna":
            draw.line((177, 79, 205, 39), INK, width=6)
            draw.ellipse((195, 28, 215, 48), fill=INK)
            draw.ellipse((199, 32, 211, 44), fill=ORANGE)
        elif name == "shell":
            draw.rounded_rectangle((70, 61, 250, 216), 70, fill=INK)
            draw.rounded_rectangle((76, 67, 244, 208), 65, fill=MINT)
            draw.arc((84, 76, 221, 193), 207, 258, fill=CREAM, width=6)
        elif name == "visor":
            draw.rounded_rectangle((85, 109, 234, 187), 33, fill="#77ab92")
            draw.rounded_rectangle((87, 105, 232, 182), 32, fill=INK)
        elif name == "eyes":
            for x in (120, 183):
                draw.rounded_rectangle((x, 125, x + 15, 147), 7, fill=CREAM)
        elif name == "mouth":
            draw.ellipse((151, 155, 169, 159), fill=ORANGE)
        elif name == "ear":
            draw.rounded_rectangle((62, 132, 85, 171), 10, fill=INK)
            draw.rounded_rectangle((67, 138, 80, 165), 6, fill=ORANGE)
        yield name, image


# Generic preview clips. Keys are normalized time and signed distance from neutral.
SWEEP = [(0, 0), (.12, .28), (.25, 1), (.31, 1), (.5, 0), (.69, -1), (.75, -1), (.88, -.28), (1, 0)]
CLIPS = {
    "turn": ("Kopf drehen", 3200, SWEEP),
    "nod": ("Nicken", 2200, SWEEP),
    "tilt": ("Kopf neigen", 3000, SWEEP),
    "blink": ("Blinzeln", 1850, [(0, 0), (.30, 0), (.36, 1), (.39, 1), (.48, 0), (1, 0)]),
    "speak": ("Sprechen", 1600, [(0, 0), (.14, .8), (.27, .12), (.48, 1), (.64, .1), (.78, .65), (1, 0)]),
    "breath": ("Atmen", 3600, [(0, 0), (.12, .12), (.38, .92), (.48, 1), (.58, .92), (.88, .12), (1, 0)]),
}


def posed(name, motion, value, x, y):
    head = name not in ("body", "scarf")
    face = name in ("eyes", "mouth", "visor")
    if motion == "turn" and head:
        depth = 22 if name in ("eyes", "mouth") else 15 if face else 6
        x = 160 + (x - 160) * (1 - .09 * abs(value)) + depth * value
    elif motion == "nod" and head:
        y = 201 + (y - 201) * (1 - .06 * value) + (9 if face else 3) * value
    elif motion == "tilt" and head:
        angle = math.radians(16 * value)
        px, py = x - 160, y - 207
        x = 160 + px * math.cos(angle) - py * math.sin(angle)
        y = 207 + px * math.sin(angle) + py * math.cos(angle)
    elif motion == "blink" and name == "eyes":
        y = 137 + (y - 137) * (1 - .87 * value)
    elif motion == "speak" and name == "mouth":
        y = 156 + (y - 156) * (1 + 2.8 * value)
        x = 160 + (x - 160) * (1 - .28 * value)
    elif motion == "breath":
        if name == "body":
            y = 287 + (y - 287) * (1 + .11 * value)
            x = 160 + (x - 160) * (1 + .06 * value)
        else:
            y -= (7 if name == "scarf" else 4) * value
    return [x, y]


def rig_and_assets():
    rig = dict(kind="RigIR", schemaVersion=1, id="preview-pilot", revisionId="pilot-1",
               canvas=dict(width=SIZE, height=SIZE), layers=[], meshes=[], deformers=[], keyforms=[], parameters=[])
    assets = {}
    for motion, (_, _, keys) in CLIPS.items():
        rig["parameters"].append(dict(id=motion, minimum=min(v for _, v in keys), maximum=1, default=0))
    for order, (name, image) in enumerate(shape_layers()):
        left, top, right, bottom = image.getbbox()
        vertices = [[left, top], [right, top], [right, bottom], [left, bottom]]
        png = BytesIO()
        image.crop((left, top, right, bottom)).save(png, "PNG")
        assets[name] = png.getvalue()
        rig["layers"].append(dict(kind="LayerAsset", schemaVersion=1, id=name, regionId=name,
            rgba=dict(assetId=name, sha256=sha256(assets[name]).hexdigest()),
            bounds=dict(x=left, y=top, width=right-left, height=bottom-top),
            provenance=dict(origin="source_visible", confidence=1)))
        rig["meshes"].append(dict(id=name, layerId=name, vertices=vertices, drawOrder=order,
            uvs=[[0, 0], [1, 0], [1, 1], [0, 1]], triangles=[[0, 1, 2], [0, 2, 3]]))
        for param in rig["parameters"]:
            motion = param["id"]
            values = sorted({param["minimum"], 0, 1})
            poses = [[posed(name, motion, v, x, y) for x, y in vertices] for v in values]
            if any(points != vertices for points in poses):
                for value, points in zip(values, poses):
                    rig["keyforms"].append(dict(meshId=name, coordinates={motion: value}, positions=points))
    return rig, assets


def build():
    rig, assets = rig_and_assets()
    renderer = RigRenderer(rig, assets)
    catalog = []
    for param in rig["parameters"]:
        motion, minimum = param["id"], param["minimum"]
        label, duration, keys = CLIPS[motion]
        clip = dict(kind="MotionClip", schemaVersion=1, id=motion, seed=0, durationMs=duration,
                    initialState=dict(physicsEnabled=False, warmupMs=0),
                    samples=[dict(timeMs=round(time * duration), inputs={motion: v}) for time, v in keys])
        timeline = MotionTimeline(clip, rig["parameters"])
        count = (1 - minimum) * 24 + 1
        columns = 7
        atlas = Image.new("RGBA", (columns * SIZE, math.ceil(count / columns) * SIZE))
        for index in range(count):
            image = renderer.frame({motion: minimum + index / 24}).image
            atlas.paste(image, ((index % columns) * SIZE, (index // columns) * SIZE))
        filename = f"{motion}.webp"
        atlas.save(ROOT / filename, lossless=True, method=4)
        catalog.append(dict(id=motion, label=label, atlas=filename, size=SIZE, columns=columns,
                            count=count, minimum=minimum, duration=duration, keys=dict(timeline.linear_tracks())[motion]))
    catalog.append(build_scarf(ROOT, rig, assets, SIZE))
    (ROOT / "catalog.js").write_text("const apexPreviewClips = " + json.dumps(catalog, indent=2) + ";\n", encoding="utf-8")


if __name__ == "__main__":
    build()
