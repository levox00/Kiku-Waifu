"""Measure newly exposed pixels from registered layer alpha, independent of the motion model."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image


def _alpha(mask):
    a = np.asarray(mask)
    if a.ndim != 2 or a.dtype not in (np.uint8, np.bool_):
        raise ValueError("Expected a single uint8 or boolean alpha channel")
    return a.astype(np.float32) / (255 if a.dtype == np.uint8 else 1)


def measure_reveal(neutral_front, posed_front, backing, expected):
    """Return full holes, partial loss and exposed backing in the expected content area.

    All coordinates refer to the same canvas. 'backing' is the composed alpha
    of the layers behind the moving object. 'expected' selects pixels where a
    backing surface is intended; it can include an opaque source background.
    """
    neutral, posed, under, expected = map(_alpha, (neutral_front, posed_front, backing, expected))
    if len({a.shape for a in (neutral, posed, under, expected)}) != 1:
        raise ValueError("Registered alpha channels must share the same dimensions")
    revealed = (neutral > posed) & (expected > 0)
    before = under + neutral * (1 - under)
    after = under + posed * (1 - under)
    # Compare in the same 8-bit precision as the exported PNG.
    loss = np.rint(before*255) - np.rint(after*255)
    missing = revealed & (loss > 0)
    holes = missing & (np.rint(after*255) == 0)
    return {"exposed": revealed, "holes": holes, "partial": missing & ~holes,
            "covered": revealed & ~missing}


def read_alpha(path):
    with Image.open(path) as image:
        if "A" in image.getbands():
            return np.array(image.getchannel("A"))
        if image.mode in ("1","L"):
            return np.array(image.convert("L"))
        raise ValueError(f"Expected a mask or explicit alpha channel: {path}")


def export_sample(front, pose, backing, expected, output):
    measured = measure_reveal(*(read_alpha(path) for path in (front, pose, backing, expected)))
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)/"sample"
        stage.mkdir()
        counts = {}
        for key,selection in measured.items():
            Image.fromarray(selection).save(stage/(key+".png"))
            counts[key] = int(selection.sum())
        (stage/"counts.json").write_text(json.dumps(counts,indent=2))
        stage.rename(output)
    return counts


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("front","pose","backing","expected","output"):
        parser.add_argument("--"+key, type=Path, required=True)
    print(json.dumps(export_sample(**vars(parser.parse_args()))))
