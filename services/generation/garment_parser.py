"""Local See-through semantic worker. Reads one flat registered image."""

import sys
from hashlib import file_digest
from pathlib import Path

import numpy as np
from PIL import Image


CHECKPOINT = "dda82b916f6c340bc5a6c3a077ff1214f9906906abe3707b1076d55b508f253f"
REVISION = "0b0608310fb7a89e32ecd7397147a249540cf1e7"


def main(weights, source, output):
    import torch
    from accelerate import init_empty_weights
    from live2d.scrap_model import VALID_BODY_PARTS_V2
    from modules.semanticsam import SemanticSam

    with weights.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != CHECKPOINT:
            raise ValueError("unexpected body parser checkpoint")
    state = torch.load(weights, weights_only=True, map_location="cpu", mmap=True)
    with init_empty_weights(include_buffers=False):
        model = SemanticSam(class_num=len(VALID_BODY_PARTS_V2))
    model.load_state_dict(state.get("state_dict", state), strict=True, assign=True)
    model.eval().to(device="cuda", dtype=torch.float32)
    with Image.open(source) as image:
        rgb = np.array(image.convert("RGB"))
    with torch.inference_mode():
        scores = model.inference(rgb, output_dtype="numpy")[0]
    best = scores.argmax(axis=0)
    result = np.zeros(best.shape, dtype=np.uint8)
    for label, name in enumerate(("topwear", "bottomwear", "neck", "face"), 1):
        channel = VALID_BODY_PARTS_V2.index(name)
        result[(best == channel) & (scores[channel] > 0)] = label
    Image.fromarray(result).save(output)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
