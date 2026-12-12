"""Build a self-contained offline review from explicitly registered, full-canvas PNGs."""

import base64
import html
import io
import json
from pathlib import Path

from PIL import Image
from apex.brand import ICON, display_name


COLORS = ("#6776cd", "#e39b34", "#cb517c", "#299da0", "#8057b6", "#61933f",
          "#bf633a", "#4581ac", "#914666")


def data_url(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def build_review(manifest, output):
    manifest = Path(manifest)
    spec = json.loads(manifest.read_text(encoding="utf-8-sig"))
    with Image.open(manifest.parent / spec["original"]) as source:
        size = source.size
        data = {"source": data_url(source.convert("RGBA")), "groups": []}
    for group in spec["groups"]:
        layers = []
        for index, entry in enumerate(group["layers"]):
            with Image.open(manifest.parent / entry["file"]) as mask:
                if mask.format != "PNG" or mask.size != size:
                    raise ValueError(f"{entry['file']}: expected a PNG at {size[0]} × {size[1]}")
                if "A" in mask.getbands() or "transparency" in mask.info:
                    alpha = mask.convert("RGBA").getchannel("A")
                elif mask.mode in ("1", "L"):
                    alpha = mask.convert("L")
                else:
                    raise ValueError(f"{entry['file']}: expected an alpha channel or grayscale mask")
                color = COLORS[index % len(COLORS)]
                bounds = alpha.getbbox()
                if bounds:
                    tile = Image.new("RGB", (bounds[2]-bounds[0], bounds[3]-bounds[1]), color)
                    tile.putalpha(alpha.crop(bounds))
                else:
                    tile = Image.new("RGBA", (1, 1))
                layers.append({"name": entry["name"], "color": color, "xy": bounds[:2] if bounds else (0, 0),
                               "image": data_url(tile)})
        if not layers:
            raise ValueError("each review group needs at least one mask")
        data["groups"].append({"name": group["name"], "layers": layers})
    if not data["groups"]:
        raise ValueError("the review needs at least one group")
    template = Path(__file__).with_name("mask_review.html").read_text(encoding="utf-8")
    icon = ""
    if ICON.is_file():
        png = base64.b64encode(ICON.read_bytes()).decode("ascii")
        icon = f'<link rel="icon" type="image/png" href="data:image/png;base64,{png}">'
    template = template.replace("<!--PRODUCT_NAME-->", html.escape(display_name()))
    template = template.replace("<!--PRODUCT_ICON-->", icon)
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    output = Path(output).resolve()
    with output.open("x", encoding="utf-8") as file:
        file.write(template.replace("<!--REVIEW_DATA-->", payload))
    return output
