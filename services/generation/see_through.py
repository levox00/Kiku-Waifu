"""Local See-through NF4 inference and semantic RGBA layer handoff."""

import errno
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
from math import isfinite
from pathlib import Path

from PIL import Image, ImageOps

from packages.schemas import validate
from packages.runtime.registration import SEE_THROUGH_REVISION as SOURCE_REVISION
from services.generation import layer_cache


CHECKPOINTS = {
    "layerdiff": ("24yearsold/seethroughv0.0.2_layerdiff3d_nf4", "96f9311ff449dc86cfaba101ce4dfb4fd4958b80"),
    "marigold": ("24yearsold/seethroughv0.0.1_marigold_nf4", "e53b344b5aa5beec7c141bd5601decaaff0898c9"),
}
TAG_ROLES = {
    "face": "face_base", "front hair": "hair_front", "back hair": "hair_back",
    "hairf": "hair_front", "hairb": "hair_back", "hair": "hair_front",
    "topwear": "torso", "neck": "neck", "mouth": "mouth", "nose": "nose",
    "bottomwear": "clothing", "legwear": "clothing", "footwear": "clothing",
    "headwear": "accessory", "earwear": "accessory", "eyewear": "accessory",
    "neckwear": "accessory", "objects": "accessory", "tail": "accessory", "wings": "accessory",
    "eyel": "eye_l", "eyer": "eye_r", "browl": "eyebrow_l", "browr": "eyebrow_r",
    "eyelash-l": "eye_l", "eyelash-r": "eye_r", "eyebrow-l": "eyebrow_l", "eyebrow-r": "eyebrow_r",
    "eyewhite-l": "eye_white_l", "eyewhite-r": "eye_white_r", "irides-l": "pupil_l", "irides-r": "pupil_r",
    "ears-l": "ear_l", "ears-r": "ear_r", "handwear-l": "hand_l", "handwear-r": "hand_r",
}


@dataclass(frozen=True)
class PreparedLayers:
    graph: dict
    layers: list[dict]
    assets: dict[str, bytes]
    source_tags: dict[str, str]
    unmapped_tags: tuple[str, ...]


def _file_sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _regular_asset(root, name):
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"asset must be inside the provider directory: {name!r}")
    return path


def import_layers(directory, *, job_id):
    """Validate cropped RGBA outputs against the provider's optimized JSON and depth order."""
    root = Path(directory).resolve(strict=True)
    manifest = json.loads(_regular_asset(root, "info.json").read_text(encoding="utf-8"))
    height, width = manifest["frame_size"]
    if any(type(n) is not int or not 1 <= n <= 2048 for n in (width, height)):
        raise ValueError("provider canvas is outside the supported resolution")
    layers, regions, assets, source_tags, unmapped = [], [], {}, {}, []
    checked = []
    for tag, values in manifest["parts"].items():
        if not re.fullmatch(r"[a-z][a-z0-9 -]{0,40}", tag):
            raise ValueError(f"invalid provider layer tag {tag!r}")
        if values["tag"] != tag:
            raise ValueError(f"inconsistent tag for provider layer {tag!r}")
        coords = values["xyxy"]
        if len(coords) != 4 or any(type(n) is not int for n in coords):
            raise ValueError(f"invalid bounds for provider layer {tag!r}")
        left, top, right, bottom = coords
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError(f"out-of-canvas provider layer {tag!r}")
        depth = values["depth_median"]
        if type(depth) not in (int, float) or not isfinite(depth):
            raise ValueError(f"invalid depth for provider layer {tag!r}")
        png = _regular_asset(root, f"{tag}.png").read_bytes()
        with Image.open(BytesIO(png)) as image:
            if (image.format != "PNG" or image.mode != "RGBA" or image.n_frames != 1
                    or image.size != (right - left, bottom - top) or image.getbbox() is None):
                raise ValueError(f"invalid cropped RGBA for provider layer {tag!r}")
        checked.append((depth, tag, coords, png))
    for index, (_, tag, (left, top, right, bottom), png) in enumerate(sorted(checked, key=lambda row: -row[0])):
        ident = f"semantic-{index:03d}"
        role = TAG_ROLES.get(tag, "other")
        if tag not in TAG_ROLES:
            unmapped.append(tag)
        regions.append({"id": ident, "role": role, "confidence": 0})
        layer = {
            "kind": "LayerAsset", "schemaVersion": 1, "id": ident, "regionId": ident,
            "rgba": {"assetId": ident, "sha256": sha256(png).hexdigest()},
            "bounds": {"x": left, "y": top, "width": right - left, "height": bottom - top},
            "provenance": {"origin": "reconstructed", "confidence": 0},
        }
        layers.append(validate(layer, expected_kind="LayerAsset"))
        assets[ident] = png
        source_tags[ident] = tag
    if not any(region["role"] == "face_base" for region in regions):
        raise ValueError("provider output has no usable face layer")
    graph = {"kind": "CharacterGraph", "schemaVersion": 1, "id": job_id,
             "canvas": {"width": width, "height": height}, "regions": regions}
    return PreparedLayers(validate(graph, expected_kind="CharacterGraph"), layers, assets, source_tags, tuple(unmapped))


def _checked_process(command, *, check_cancel, timeout, **options):
    """Reap the owned worker on cancellation or timeout before the job releases its lease."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, **options) as process:
        try:
            while True:
                check_cancel()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    code = process.wait(timeout=min(0.25, remaining))
                except subprocess.TimeoutExpired:
                    continue
                if code:
                    raise subprocess.CalledProcessError(code, command)
                return
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def _run_provider(command, checkout, env, log, timeout_s, attempts, check_cancel=None):
    deadline = time.monotonic() + timeout_s
    for number in (1, 2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(command, timeout_s)
        attempt = {"number": number}
        attempts.append(attempt)
        try:
            opts = dict(cwd=checkout, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=remaining)
            if check_cancel is None:
                subprocess.run(command, check=True, **opts)
            else:
                _checked_process(command, check_cancel=check_cancel, **opts)
        except OSError as exc:
            attempt.update(error=type(exc).__name__, errno=exc.errno, winerror=getattr(exc, "winerror", None))
            busy = attempt["winerror"] in (32, 33) or exc.errno in (errno.ETXTBSY, errno.EBUSY, errno.EAGAIN)
            if not busy or number == 2 or deadline - time.monotonic() <= 0.5:
                raise
            attempt["backoffSeconds"] = 0.5
            log.write(b"Transient launch failure; retrying in 0.5 seconds.\n")
            log.flush()
            time.sleep(0.5)
        except subprocess.CalledProcessError as exc:
            attempt["exitCode"] = exc.returncode
            raise
        except subprocess.TimeoutExpired:
            attempt["error"] = "timeout"
            raise
        else:
            attempt["exitCode"] = 0
            return


class SeeThrough:
    """Use a pinned source checkout and user-local verified checkpoints without a hosted endpoint."""

    def run_inference(self, command, checkout, env, log, timeout_s, attempts):
        options = {"check_cancel": self.check_cancel} if getattr(self, "check_cancel", None) is not None else {}
        _run_provider(command, checkout, env, log, timeout_s, attempts, **options)

    def parse_garment(self, checkpoint, source, output):
        from . import garment_parser
        worker = Path(garment_parser.__file__).resolve()
        command = [self.python, "-B", worker, checkpoint, source, output]
        options = dict(timeout=180, cwd=self.checkout,
                       env=os.environ | {"PYTHONPATH": str(self.checkout / "common"), "HF_HUB_OFFLINE": "1"})
        if getattr(self, "check_cancel", None) is None:
            subprocess.run(command, check=True, **options)
        else:
            _checked_process(command, check_cancel=self.check_cancel, **options)

    def __init__(self, *, python, checkout, weights, bnb_cuda=None):
        self.python = Path(python).resolve(strict=True)
        self.checkout = Path(checkout).resolve(strict=True)
        self.weights = Path(weights).resolve(strict=True)
        if bnb_cuda is not None and not re.fullmatch(r"[0-9]{3}", bnb_cuda):
            raise ValueError("the bitsandbytes CUDA override must have three digits")
        self.bnb_cuda = bnb_cuda
        revision = subprocess.run(["git", "-C", str(self.checkout), "rev-parse", "HEAD"],
                                  capture_output=True, check=True, text=True, timeout=15).stdout.strip()
        changes = subprocess.run(["git", "-C", str(self.checkout), "status", "--porcelain"],
                                 capture_output=True, check=True, text=True, timeout=15).stdout.strip()
        if revision != SOURCE_REVISION or changes:
            raise ValueError("expected the pinned, unmodified See-through checkout")
        manifest = (self.weights / "manifest.json").read_bytes()
        self.manifest_digest = sha256(manifest).hexdigest()
        self.models = json.loads(manifest)
        for role, (repo, revision) in CHECKPOINTS.items():
            pinned = self.models[role]
            if (pinned["repo"], pinned["revision"]) != (repo, revision):
                raise ValueError(f"checkpoint provenance mismatch for {role}")
            root = (self.weights / role).resolve(strict=True)
            actual = {file.relative_to(root).as_posix() for file in root.rglob("*")
                      if file.is_file() and file.relative_to(root).parts[0] != ".cache"}
            if actual != pinned["files"].keys():
                raise ValueError(f"checkpoint file inventory mismatch for {role}")
            for name, binding in pinned["files"].items():
                file = _regular_asset(root, name)
                if file.stat().st_size != binding["bytes"] or _file_sha256(file) != binding["sha256"]:
                    raise ValueError(f"checkpoint integrity mismatch for {role}/{name}")

    def write_registered_work(self, diagnostics, destination, request):
        """Retain the provider input raster on cold runs and reproduce it on cache hits."""
        fullpage = diagnostics / "provider/input/src_img.png"
        if fullpage.is_file():
            shutil.copyfile(fullpage, destination)
        else:
            program = """import sys
import numpy as np
from PIL import Image
from utils.cv import center_square_pad_resize
with Image.open(sys.argv[1]) as image:
    raster = center_square_pad_resize(np.asarray(image.convert('RGBA')), int(sys.argv[3]))
Image.fromarray(raster).save(sys.argv[2])
"""
            subprocess.run([str(self.python), "-B", "-c", program, str(diagnostics / "input.png"),
                            str(destination), str(request["resolution"])], check=True, timeout=60, cwd=self.checkout,
                           env=os.environ | {"PYTHONPATH": str(self.checkout / "common")})
        with Image.open(destination) as image:
            if image.mode != "RGBA" or image.format != "PNG" or image.size != (request["resolution"],) * 2:
                raise ValueError("provider full-page input raster differs from its declared format")

    def decompose_job(self, job, image_png, destination, *, cache_dir=None, timeout_s=600):
        """Resolve the default single-image decompose stage to the zero-cost local provider."""
        validate(job, expected_kind="JobConfig")
        if job["imageMode"] != "single" or job["profile"] != "default":
            raise ValueError("the local decompose stage supports single images with profile 'default'")
        if sha256(image_png).hexdigest() != job["input"]["primary"]["sha256"]:
            raise ValueError("input bytes do not match the authorized job digest")
        return self.decompose(image_png, destination, job_id=job["jobId"], seed=job["seed"],
                              cache_dir=cache_dir, timeout_s=timeout_s)

    def _runtime_profile(self, env):
        probe = """
import json, platform, sys
from importlib.metadata import distributions
versions = sorted((d.metadata["Name"].lower(), d.version) for d in distributions() if d.metadata["Name"])
print(json.dumps({"python": sys.version, "platform": platform.platform(), "packages": versions}))
"""
        runtime = subprocess.run([str(self.python), "-B", "-c", probe], cwd=self.checkout, env=env,
                                 check=True, capture_output=True, timeout=30)
        devices = subprocess.run(["nvidia-smi", "--query-gpu=uuid,driver_version", "--format=csv,noheader"],
                                 check=True, capture_output=True, timeout=15)
        return {"environmentSha256": layer_cache.cache_key(json.loads(runtime.stdout)),
                "devicesSha256": sha256(devices.stdout.strip()).hexdigest(),
                "cudaEnvironment": {name: env.get(name) for name in (
                    "CUDA_VISIBLE_DEVICES", "CUDA_DEVICE_ORDER", "CUBLAS_WORKSPACE_CONFIG",
                    "NVIDIA_TF32_OVERRIDE", "TORCH_ALLOW_TF32_CUBLAS_OVERRIDE")}}

    def decompose(self, image_png, destination, *, job_id, seed=42, resolution=512, depth_resolution=384,
                  steps=16, group_offload=False, timeout_s=600, cache_dir=None):
        """Run an isolated-process, local-only inference over one explicitly supplied PNG."""
        for size in (resolution, depth_resolution):
            if type(size) is not int or not 256 <= size <= 1024 or size % 64:
                raise ValueError("inference resolutions must be multiples of 64 from 256 to 1024")
        if type(steps) is not int or not 1 <= steps <= 50:
            raise ValueError("inference steps must be an integer from 1 to 50")
        if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
            raise ValueError("seed must be an unsigned 32-bit integer")
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", job_id):
            raise ValueError("job ID is outside the CharacterGraph identifier contract")
        if type(group_offload) is not bool or type(timeout_s) not in (int, float) or not isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("expected a boolean offload flag and positive finite timeout")
        with Image.open(BytesIO(image_png)) as image:
            if image.format != "PNG" or image.n_frames != 1 or max(image.size) > 4096:
                raise ValueError("expected a single flat PNG no larger than 4096 pixels per side")
            source = ImageOps.exif_transpose(image).convert("RGBA")
            if source.getbbox() is None:
                raise ValueError("input image is transparent")
        out = Path(destination).absolute()
        out.mkdir()
        source.save(out / "input.png")
        output = out / "provider"
        request = {
            "inputSha256": sha256(image_png).hexdigest(), "stagedInputSha256": _file_sha256(out / "input.png"),
            "sourceRevision": SOURCE_REVISION, "checkpointRevisions": {k: v[1] for k, v in CHECKPOINTS.items()},
            "checkpointManifestSha256": self.manifest_digest, "handoffVersion": 1,
            "seed": seed, "resolution": resolution, "depthResolution": depth_resolution, "steps": steps,
            "quantization": "nf4", "groupOffload": group_offload, "bnbCudaVersion": self.bnb_cuda, "cost": 0,
        }
        env = os.environ | {
            "PYTHONPATH": str(self.checkout / "common"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
        }
        env.pop("HF_TOKEN", None)
        env.pop("BNB_CUDA_VERSION", None)
        if self.bnb_cuda is not None:
            env["BNB_CUDA_VERSION"] = self.bnb_cuda
        entry = None
        if cache_dir is not None:
            root = Path(cache_dir).resolve()
            root.mkdir(parents=True, exist_ok=True)
            request["runtime"] = self._runtime_profile(env)
            request["cacheKey"] = layer_cache.cache_key(request)
            entry = root / (request["cacheKey"] + ".zip")
        (out / "request.json").write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
        command = [
            str(self.python), "-B", "-u", str(self.checkout / "inference/scripts/inference_psd_quantized.py"),
            "--srcp", str(out / "input.png"), "--save_dir", str(output),
            "--seed", str(seed), "--num_inference_steps", str(steps),
            "--resolution", str(resolution), "--resolution_depth", str(depth_resolution),
            "--repo_id_layerdiff", str(self.weights / "layerdiff"), "--repo_id_depth", str(self.weights / "marigold"),
            "--quant_mode", "nf4", "--group_offload" if group_offload else "--no_group_offload", "--tblr_split",
        ]
        optimized = output / "input" / "optimized"
        optimized.parent.mkdir(parents=True)
        cache_state, prepared = ("disabled", None) if entry is None else layer_cache.restore(
            entry, optimized, import_layers, job_id)
        run = {"cache": cache_state, "cacheKey": request.get("cacheKey"), "attempts": [], "status": "failed"}
        try:
            if prepared is None:
                with (out / "provider.log").open("wb") as log:
                    self.run_inference(command, self.checkout, env, log, timeout_s, run["attempts"])
                prepared = import_layers(optimized, job_id=job_id)
                if entry is not None:
                    try:
                        layer_cache.publish(entry, optimized, prepared)
                    except OSError as exc:
                        run["cacheWriteError"] = {"errno": exc.errno, "winerror": getattr(exc, "winerror", None)}
            result = {
                "graph": prepared.graph, "layers": prepared.layers, "tags": prepared.source_tags,
                "unmappedTags": prepared.unmapped_tags,
            }
            (out / "layers.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            run["status"] = "ready"
        finally:
            (out / "provider-result.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
        return prepared
