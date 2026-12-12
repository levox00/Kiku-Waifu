"""Inference-only reader for the publisher's INT8 ConvRot tensors."""
import json
import math
from functools import lru_cache

import torch
from safetensors import safe_open
from torch import nn
from torch.nn import functional as F


@lru_cache(maxsize=12)
def rotation(width, device, dtype):
    base = torch.ones((4, 4), device=device, dtype=dtype)
    # The regular H4 has its four negatives on the anti-diagonal.
    base[torch.arange(4), torch.arange(3, -1, -1)] = -1
    result = base
    while result.shape[0] < width:
        result = torch.kron(result, base)
    if result.shape[0] != width:
        raise ValueError(f"Unsupported ConvRot group size {width}")
    return result / math.sqrt(width)


def rotate(x, width):
    if not width:
        return x
    return (x.reshape(-1, width) @ rotation(width, x.device, x.dtype)).reshape_as(x)


class Int8Rows(nn.Module):
    def __init__(self, weight, scale, group, embedding):
        super().__init__()
        if weight.dtype != torch.int8 or tuple(scale.shape) != (weight.shape[0], 1):
            raise ValueError("Invalid INT8 row weights or scales")
        self.register_buffer("weight", weight)
        self.register_buffer("scale", scale.float())
        self.group = group
        self.embedding = embedding

    def forward(self, x):
        if self.embedding:
            return rotate(self.weight[x].float() * self.scale[x], self.group).bfloat16()
        shape = x.shape[:-1]
        rows = rotate(x.reshape(-1, self.weight.shape[1]).bfloat16(), self.group)
        outputs = []
        for batch in rows.split(512):
            values = batch.float()
            scale = (values.abs().amax(dim=1, keepdim=True) / 127).clamp_min(1e-12)
            act = (values / scale).round().clamp(-127, 127).to(torch.int8)
            # CUDA's integer GEMM needs more than 16 rows, including the
            # last partial chunk of a larger projection.
            rows_needed = max(32, len(act) + (-len(act)) % 16)
            padded = F.pad(act, (0, 0, 0, rows_needed-len(act)))
            accum = torch._int_mm(padded, self.weight.T)[:len(act)].float()
            outputs.append((accum * scale * self.scale.T).bfloat16())
        return torch.cat(outputs).reshape(*shape, self.weight.shape[0])


def load_layers(model, path, prefix="", device="cuda", fused_qkv=False):
    """Load every parameter of the supplied architecture, failing on missing or incompatible keys."""
    with safe_open(str(path), framework="pt", device="cpu") as source:
        for name, old in list(model.named_parameters()):
            module_name, attr = name.rsplit(".", 1)
            module = model.get_submodule(module_name)
            key = prefix + module_name
            row_slice = slice(None)
            if fused_qkv and module_name.split(".")[-1] in ("q_proj", "k_proj", "v_proj"):
                base, projection = key.rsplit(".", 1)
                key = base + ".qkv"
                index = ("q_proj", "k_proj", "v_proj").index(projection)
                row_slice = slice(index * old.shape[0], (index + 1) * old.shape[0])
            value = source.get_slice(key + "." + attr)[row_slice]
            if old.shape != value.shape:
                raise ValueError(f"Shape mismatch for {name}: {old.shape} vs {value.shape}")
            if value.dtype != torch.int8:
                setattr(module, attr, nn.Parameter(value.to(device, torch.bfloat16), requires_grad=False))
                continue
            if attr != "weight" or not isinstance(module, (nn.Linear, nn.Embedding)) or getattr(module, "bias", None) is not None:
                raise ValueError(f"Unsupported INT8 module {name}")
            info = json.loads(bytes(source.get_tensor(key + ".comfy_quant").tolist()))
            if info["format"] != "int8_tensorwise":
                raise ValueError(f"Unsupported quantization metadata for {name}: {info}")
            group = info["convrot_groupsize"] if info.get("convrot") else 0
            scale = source.get_slice(key + ".weight_scale")[row_slice].to(device)
            model.set_submodule(module_name, Int8Rows(value.to(device), scale, group, isinstance(module, nn.Embedding)))
    return model.to(device).eval()
