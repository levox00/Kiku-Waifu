"""Local FLUX 3 Klein worker. One original, one part, one transparent underlay per job."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import numpy as np
from PIL import Image
if __package__:
    from .part_views import local_views,load_contour_guide
    from .convrot import load_layers
else:
    from part_views import local_views,load_contour_guide
    from convrot import load_layers
import torch
from accelerate import init_empty_weights
from safetensors.torch import load_file
from transformers import AutoConfig, AutoTokenizer
from transformers.models.qwen3_vl.modeling_qwen3_vl import Qwen3VLTextModel


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(os.environ.get("KIKU_RESEARCH", ROOT / "research")).expanduser() / "upstream/flux3-klein/src"))
from flux3.autoencoder import AutoEncoder
from flux3.dit import DiT
from flux3.pipeline import pack, scaled_ids, to_pil, to_tensor
from flux3.text_encoder import TextEncoder

DIT = "diffusion_models/flux3-image-klein-int8-convrot.safetensors"
TEXT = "text_encoders/qwen3vl_4b_int8_convrot.safetensors"
VAE = "vae/flux2-vae.safetensors"


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def mask(path, size):
    with Image.open(path) as image:
        values = np.asarray(image.convert("L"))
        if image.size != size or not np.isin(values, [0, 255]).all() or not values.any():
            raise ValueError(f"Expected a nonempty binary mask in source coordinates: {path}")
    return values != 0


def layer(image, selection):
    pixels = np.zeros((*selection.shape, 4), dtype=np.uint8)
    pixels[selection, :3] = np.asarray(image)[selection]
    pixels[selection, 3] = 255
    return Image.fromarray(pixels)


def encode_prompt(path, config_path, prompt):
    config = AutoConfig.from_pretrained(config_path, local_files_only=True).text_config
    config._attn_implementation = "sdpa"
    with init_empty_weights():
        language = Qwen3VLTextModel(config)
    tokenizer = AutoTokenizer.from_pretrained(config_path, local_files_only=True)
    tokenizer.padding_side = "right"
    template = json.loads((config_path / "chat_template.json").read_text(encoding="utf-8"))
    tokenizer.chat_template = template["chat_template"]
    encoder = SimpleNamespace(model=load_layers(language, path, "model.language_model."),
                              processor=SimpleNamespace(tokenizer=tokenizer, apply_chat_template=tokenizer.apply_chat_template),
                              device="cuda")
    return TextEncoder.encode(encoder, prompt)


def vae(weights):
    with torch.device("meta"):
        model = AutoEncoder()
    model.load_state_dict(load_file(str(weights / VAE)), assign=True)
    return model.eval().to("cuda", torch.float32)


def free_cache():
    gc.collect()
    torch.cuda.empty_cache()


@torch.inference_mode()
def synthesize(original, guide, edit, caption, seed, weights, config_path):
    print("Encoding part description", flush=True)
    text = encode_prompt(weights / TEXT, config_path, caption)
    free_cache()
    encoder = vae(weights)
    original_tokens, ids = encoder.encode(to_tensor(original).cuda())
    clean, _ = encoder.encode(to_tensor(guide).cuda())
    del encoder
    free_cache()
    edit = torch.from_numpy(np.asarray(edit).copy().astype(np.float32))[None, None].cuda()
    cells = torch.nn.functional.max_pool2d(edit, 16, 16).reshape(-1, 1).bool()
    noise = torch.randn(clean.shape, generator=torch.Generator().manual_seed(seed)).bfloat16().float().cuda()
    strength = 0.38
    start = clean.lerp(noise, strength)
    ref_ids = scaled_ids(ids)
    ref_ids[:, 3] = -1
    packed = pack([[text, (original_tokens.bfloat16(), ref_ids), (start, scaled_ids(ids))]])
    with torch.device("meta"):
        model = DiT(flow_map=True)
    model = load_layers(model, weights / DIT, fused_qkv=True)
    schedule = torch.linspace(strength, 0., 7).tolist()
    with torch.autocast("cuda", dtype=torch.bfloat16):
        for i, (t, target) in enumerate(zip(schedule, schedule[1:]), 1):
            packed.timesteps["image"].fill_(t)
            velocity = model(packed, timesteps_ref=torch.tensor([target], device="cuda"))
            step = packed.data["image"] + (target-t)*velocity
            packed.data["image"] = torch.where(cells, step, clean.lerp(noise, target))
            print(f"Part sampling {i}/6", flush=True)
    del model
    free_cache()
    decoded = vae(weights).decode(packed.data["image"], ids)
    if not torch.isfinite(decoded).all():
        raise ValueError("Non-finite model prediction")
    return to_pil(decoded)


def verify_weights(weights, manifest):
    for key in (DIT, TEXT, VAE):
        if digest(weights / key) != manifest["expectedFiles"][key]["sha256"]:
            raise ValueError(f"Invalid weight hash for {key}")


def run(job_path, weights, config_path, destination, *, checked_profile=None):
    job = json.loads(job_path.read_text(encoding="utf-8"))
    base = job_path.parent
    source = base / job["source"]
    if digest(source) != job["sourceSha256"]:
        raise ValueError("Source hash differs from the job")
    with Image.open(source) as image:
        observed = image.convert("RGBA")
    original = observed.convert("RGB")
    visible, hidden, occluder = (mask(base / job[key], original.size) for key in ("visible", "hidden", "occluder"))
    palette_guide = job.get("guideBasis") == "closed-seam-palette" and job.get("cavityGuide") is True
    if ((visible & occluder).any() and not palette_guide) or (hidden & ~occluder).any():
        raise ValueError("The hidden extension must be inside the occluder and disjoint from observed pixels")
    if destination.exists():
        raise FileExistsError(destination)
    manifest = json.loads((base / job["profile"]).read_text(encoding="utf-8"))
    if checked_profile is None:
        verify_weights(weights,manifest)
    elif manifest != checked_profile:
        raise ValueError("Part request differs from the verified model profile")
    box, reference, guide, edit = local_views(original, visible, hidden, occluder,
                                              flat_fill=job.get("flatFillGuide") is True,
                                              cavity_guide=job.get("cavityGuide") is True,
                                              contour=load_contour_guide(job,base,original.size))
    if job.get("excludeOccluderFromReference") is True:
        reference = Image.composite(guide,reference,edit.convert("L"))
    result = synthesize(reference, guide, edit, job["caption"], job["seed"], weights, config_path)
    raw = original.copy()
    raw.paste(result.resize((box[2]-box[0], box[3]-box[1]), Image.Resampling.LANCZOS), box)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "part"
        stage.mkdir()
        raw.save(stage / "prediction.png")
        layer(raw, hidden).save(stage / "extension.png")
        known = np.asarray(observed).copy()
        known[~visible] = 0
        Image.fromarray(known).save(stage / "visible.png")
        receipt = dict(inputSha256=job["sourceSha256"], outputSha256=digest(stage / "prediction.png"),
                       jobSha256=digest(job_path), profileRevision=manifest["revision"], seed=job["seed"],
                       box=box, inferenceSize=reference.size, hiddenPixels=int(hidden.sum()), steps=6,
                       strength=0.38, runtime="APEX PyTorch ConvRot INT8", device=torch.cuda.get_device_name())
        (stage / "receipt.json").write_text(json.dumps(receipt, indent=2))
        stage.rename(destination)


if __name__ == "__main__":
    os.environ["HF_HUB_OFFLINE"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("job", "weights", "tokenizer", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    args = parser.parse_args()
    run(args.job, args.weights, args.tokenizer, args.output)
