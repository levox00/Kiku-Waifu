"""GPU regression for fused Q/K/V row order, rotation and the embedding inverse."""
import json
from pathlib import Path
import tempfile
import unittest

import torch
from safetensors.torch import save_file
from torch import nn

from convrot import Int8Rows, load_layers, rotation


@unittest.skipUnless(torch.cuda.is_available(), "CUDA worker test")
class ConvRotTest(unittest.TestCase):
    def test_packed_rows_and_embedding(self):
        rng = torch.Generator().manual_seed(4600)
        weight = torch.randint(-127, 128, (768, 256), dtype=torch.int8, generator=rng)
        scale = torch.rand((768, 1), generator=rng) / 100
        meta = {"format":"int8_tensorwise", "convrot":True, "convrot_groupsize":256}
        keys = {"b.qkv.weight":weight, "b.qkv.weight_scale":scale,
                "b.qkv.comfy_quant":torch.tensor(list(json.dumps(meta).encode()), dtype=torch.uint8)}
        with torch.device("meta"):
            model = nn.Module()
            model.b = nn.ModuleDict({k:nn.Linear(256,256,bias=False) for k in ("q_proj","k_proj","v_proj")})
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fused.safetensors"
            save_file(keys, str(path))
            load_layers(model, path, fused_qkv=True)
        x = torch.randn((19,256), generator=rng).cuda().bfloat16()
        h = rotation(256, x.device, torch.float32)
        torch.testing.assert_close(h @ h.T, torch.eye(256, device=x.device))
        reference = (weight.cuda().float() * scale.cuda()) @ h.T
        for i, projection in enumerate(model.b.values()):
            actual = projection(x).float()
            expected = x.float() @ reference[i*256:(i+1)*256].T
            self.assertLess(float((actual-expected).norm()/expected.norm()), 0.02)
        projection = model.b["q_proj"]
        for size in (1, 16, 513, 528):
            batch = x.repeat((size+len(x)-1)//len(x),1)[:size]
            expected = projection(x).repeat((size+len(x)-1)//len(x),1)[:size]
            torch.testing.assert_close(projection(batch),expected,rtol=0,atol=0)
        emb = Int8Rows(weight.cuda(), scale.cuda(), 256, True)
        idx = torch.tensor([[19, 627, 42]], device=x.device)
        torch.testing.assert_close(emb(idx), reference[idx].bfloat16())


if __name__ == "__main__":
    unittest.main()
