"""Single-image creator job shared by the CLI and future desktop clients."""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PIL import Image

from packages.runtime.project import json_bytes, open_project
from packages.runtime.parts import parts_manifest
from packages.runtime.registration import REGISTERED_WORK
from packages.runtime.visibility import DIRECTORY, visibility_files, visibility_index, write_visibility
from packages.runtime.replay import capture_replay
from packages.schemas import validate
from services.generation import jobs
from services.generation.layer_rig import build_layer_rig
from services.generation.garment import recover_missing_garment
from services.generation.ear_depth import infer_occlusion, apply_rig_order
from services.generation.lash_coverage import revealed_lashes, apply_rig_coverage
from services.generation.nose_rig import separate_nose
from services.generation.source_color import transfer_source_color
from services.generation.see_through import SeeThrough


ROOT = Path(__file__).resolve().parents[2]
RESEARCH = Path(os.environ.get("KIKU_RESEARCH", ROOT / "research")).expanduser().resolve()
RIGGER = "714e7cc9191f1ef6c9a1732c80e8b566ec127d6b"
RIG_ADAPTER = "layer-rig-v13-revealed-lashes"


def _rigger_path():
    checkout = RESEARCH / "upstream/image2live2d"
    def git(*args):
        return subprocess.check_output(["git", "-C", str(checkout), *args], text=True, timeout=15).strip()
    if git("rev-parse", "HEAD") != RIGGER or git("status", "--porcelain"):
        raise ValueError("the local rigging checkout differs from the verified revision")
    src = checkout / "src"
    loaded = sys.modules.get("image2live2d")
    if loaded is not None and not Path(loaded.__file__).resolve().is_relative_to(src):
        raise ValueError("different image2live2d library already loaded")
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def _local_tools():
    _rigger_path()
    return SeeThrough(python=RESEARCH / "runtime/see-through/Scripts/python.exe",
                      checkout=RESEARCH / "upstream/see-through",
                      weights=RESEARCH / "weights/see-through-nf4", bnb_cuda="130")


def single_image_job(image_png, seed=42):
    digest = sha256(image_png).hexdigest()
    return validate({
        "kind": "JobConfig", "schemaVersion": 1, "jobId": "avatar-" + digest[:16], "seed": seed,
        "profile": "default", "imageMode": "single", "baselineRig": "required", "capabilities": [],
        "input": {"primary": {"assetId": "source", "sha256": digest}, "references": []},
        "exportTargets": ["native"], "budget": {"allowPaidCalls": False},
    }, expected_kind="JobConfig")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _write(path, document):
    path.write_bytes(json_bytes(document))


def _record(stages, project, ident, started, implementation, paths, config):
    outputs = {}
    for path in sorted(paths):
        with path.open("rb") as stream:
            outputs[path.relative_to(project).as_posix()] = file_digest(stream, "sha256").hexdigest()
    dependencies = {stages[-1]["id"]: sha256(json_bytes(stages[-1])).hexdigest()} if stages else {}
    stages.append({"id": ident, "version": 1, "status": "complete", "started": started,
                   "finished": _now(), "implementation": implementation, "configuration": config,
                   "dependsOn": dependencies, "outputs": outputs})


def _preview_clip(rig):
    params = {p["id"]: p for p in rig["parameters"]}
    # Fractions of the available range from rest to an extremum.
    poses = [
        (0, (0, 0, 0, 0, 0)), (160, (0, 0, 0, 0, 0)), (240, (1, 0, 0, 0, 0)),
        (320, (1, 0, -1, -1, 1)), (400, (0.67, 0.5, -0.5, -0.5, 0.55)),
        (480, (0, 0, -1, -1, 0)), (560, (-0.73, -0.4, 0, 0, 0.85)),
        (640, (-0.5, 0, 0, 0, 0.45)), (800, (0, 0, 0, 0, 0)), (960, (0, 0, 0, 0, 0)),
    ]
    controls = ("ParamAngleX", "ParamAngleY", "ParamEyeLOpen", "ParamEyeROpen", "ParamMouthOpenY")
    samples = []
    for time_ms, fractions in poses:
        inputs = {}
        for ident, fraction in zip(controls, fractions, strict=True):
            if ident in params:
                p = params[ident]
                bound = p["minimum"] if fraction < 0 else p["maximum"]
                inputs[ident] = p["default"] + abs(fraction) * (bound - p["default"])
        if not inputs:
            raise ValueError("the generated rig has no available basic preview controls")
        samples.append({"timeMs": time_ms, "inputs": inputs})
    return validate({"kind": "MotionClip", "schemaVersion": 1, "id": "basic-motion-v1", "seed": 0,
                     "durationMs": 960, "samples": samples,
                     "initialState": {"physicsEnabled": False, "warmupMs": 0}}, expected_kind="MotionClip")


def _preview(project, rig, assets, check_cancel=None):
    clip = _preview_clip(rig)
    _write(project / "clip.json", clip)
    capture = project / "preview"
    trace = capture_replay(rig, assets, clip, capture, fps=25, check_cancel=check_cancel)
    hashes = [frame["sha256"] for frame in trace["frames"]]
    if len(set(hashes)) < 2 or hashes[0] != hashes[-1]:
        raise ValueError("the native preview lacks visible movement or a neutral return")
    frames = []
    for row in trace["frames"]:
        with Image.open(capture / row["file"]) as source:
            canvas = Image.new("RGBA", source.size, (232, 234, 239, 255))
            canvas.alpha_composite(source)
            frames.append(canvas.convert("RGB"))
    frames[0].save(project / "preview.gif", save_all=True, append_images=frames[1:],
                   duration=40, loop=0, disposal=2)
    return trace


def prepare_job(image_png, destination, *, job=None, workspace=None):
    """Prepare an independently addressable job without starting inference."""
    dest = Path(destination).absolute()
    if os.path.lexists(dest):
        raise FileExistsError(f"project destination already exists: {dest}")
    job = single_image_job(image_png) if job is None else validate(job, expected_kind="JobConfig")
    if (job["imageMode"] != "single" or job["profile"] != "default" or job["exportTargets"] != ["native"]
            or job["capabilities"] or job.get("actions")):
        raise ValueError("this creator implements default single-image native jobs with the standard rig")
    if sha256(image_png).hexdigest() != job["input"]["primary"]["sha256"]:
        raise ValueError("source PNG digest differs from the job")
    work = Path(workspace).resolve() if workspace is not None else dest.parent / ".apex-work"
    if work.is_relative_to(dest.resolve()):
        raise ValueError("workspace must be outside the published project")
    dest.parent.mkdir(parents=True, exist_ok=True)
    run = work / "runs" / uuid4().hex
    run.mkdir(parents=True)
    (run / "source.png").write_bytes(image_png)
    _write(run / "job.json", job)
    _write(run / "request.json", {"version":1, "destination":str(dest), "implementation":jobs.fingerprint(),
                                   "jobSha256":sha256(json_bytes(job)).hexdigest()})
    jobs.atomic_json(run / "result.json", {"status":"ready", "jobId":job["jobId"], "completedStages":[]})
    return run


def _input(project, stages, image_png, job):
    active, started = "input", _now()
    (project / "source.png").write_bytes(image_png)
    _write(project / "job.json", job)
    with Image.open(project / "source.png") as original:
        if original.format != "PNG" or original.n_frames != 1 or max(original.size) > 4096:
            raise ValueError("expected one flat PNG up to 4096 pixels per side")
        canvas = list(original.size)
        original.load()
    _record(stages, project, active, started, "job-config-v1", project.iterdir(),
            {"imageMode": "single", "sourceSize": canvas})



def _decompose(project, stages, image_png, job, provider, diagnostics, work):
    active, started = "decompose", _now()
    parts = provider.decompose_job(job, image_png, diagnostics, cache_dir=work / "layer-cache")
    directory = project / "decomposition"
    directory.mkdir()
    for name in ("request.json", "provider-result.json"):
        shutil.copyfile(diagnostics / name, directory / name)
    shutil.copyfile(diagnostics / "input.png", directory / "work.png")
    request = json.loads((directory / "request.json").read_bytes())
    provider.write_registered_work(diagnostics, project / REGISTERED_WORK, request)
    parts, repair = recover_missing_garment(parts, provider, project / REGISTERED_WORK, diagnostics)
    if "classesSha256" in repair:
        shutil.copyfile(diagnostics / "garment-classes.png", directory / "garment-classes.png")
    repair["inputHandoffSha256"] = sha256((diagnostics / "layers.json").read_bytes()).hexdigest()
    handoff = {"graph":parts.graph, "layers":parts.layers, "tags":parts.source_tags,
               "unmappedTags":parts.unmapped_tags, "garmentRecovery":repair}
    with Image.open(project / REGISTERED_WORK) as registered:
        occlusion = infer_occlusion(parts, registered)
        coverage = revealed_lashes(parts, registered, occlusion) if occlusion else []
    if occlusion:
        handoff["earOcclusion"] = occlusion
    if coverage:
        handoff["lashCoverage"] = coverage
    _write(directory / "layers.json", handoff)
    for ident, png in parts.assets.items():
        (directory / f"{ident}.png").write_bytes(png)
    _record(stages, project, active, started, request["sourceRevision"], directory.iterdir(),
            {"providerCacheKey": request["cacheKey"], "seed": job["seed"], "providerCost": 0})
    return occlusion


def _rig(project, stages, job):
    active, started = "rig", _now()
    directory = project / "decomposition"
    request = jobs.read(directory / "request.json")
    handoff = jobs.read(directory / "layers.json")
    assets = {}
    for layer in handoff["layers"]:
        for key in ("rgba", "mask"):
            if key in layer:
                ident = layer[key]["assetId"]
                assets[ident] = (directory / f"{ident}.png").read_bytes()
    with Image.open(project / "source.png") as original:
        canvas = list(original.size)
        orientation = original.getexif().get(274, 1)
    revision = "rig-" + sha256(json_bytes([RIGGER, RIG_ADAPTER, stages[-1]["outputs"]["decomposition/layers.json"],
                                           stages[-1]["outputs"][REGISTERED_WORK]])).hexdigest()
    built = build_layer_rig(handoff["graph"], handoff["layers"], assets, revision_id=revision)
    if handoff.get("earOcclusion"):
        apply_rig_order(built.rig, built.graph, handoff["earOcclusion"])
    if handoff.get("lashCoverage"):
        apply_rig_coverage(built.rig, built.graph, built.assets, handoff["lashCoverage"])
    with Image.open(project / REGISTERED_WORK) as registered:
        transfer_source_color(built.rig, built.assets, registered)
    separate_nose(built.rig, built.graph, built.assets)
    validate(built.graph, expected_kind="CharacterGraph")
    validate(built.rig, expected_kind="RigIR")
    _write(project / "rig.json", built.rig)
    _write(project / "character.json", built.graph)
    with Image.open(directory / "work.png") as work_image:
        inventory = parts_manifest(job, built.rig, built.graph, handoff,
                                   request, canvas, work_image.size, source_orientation=orientation,
                                   registered_digest=stages[-1]["outputs"][REGISTERED_WORK])
    _write(project / "parts.json", inventory)
    textures = project / "textures"
    textures.mkdir()
    for data in built.assets.values():
        (textures / (sha256(data).hexdigest() + ".png")).write_bytes(data)
    _record(stages, project, active, started, RIGGER,
            [project / "rig.json", project / "character.json", project / "parts.json", *textures.iterdir()],
            {"adapter": RIG_ADAPTER, "revisionId": revision})


def _render_preview(project, stages, check_cancel):
    active, started = "preview", _now()
    rig = jobs.read(project / "rig.json")
    inventory = jobs.read(project / "parts.json")
    assets = {}
    for layer in rig["layers"]:
        for key in ("rgba", "mask", "registeredRgbMask"):
            if key in layer:
                binding = layer[key]
                assets[binding["assetId"]] = (project / "textures" / (binding["sha256"] + ".png")).read_bytes()
    trace = _preview(project, rig, assets, check_cancel)
    neutral = trace["frames"][0]
    visibility = visibility_index(inventory, stages[-1]["outputs"]["parts.json"], neutral["sha256"])
    write_visibility(project / DIRECTORY, rig, assets, inventory, visibility,
                     project / "preview" / neutral["file"])
    _record(stages, project, active, started, "apex-rigir-cpu-v1",
            [project / "clip.json", project / "preview.gif", project / "preview/trace.json",
             *(project / "preview/frames").iterdir(), *(project / p for p in visibility_files(visibility))],
            {"fps": 25, "clip": "basic-motion-v1", "poseVisibilityVersion": 1})


def run_job(run, *, provider=None):
    """Run or resume a prepared job. The execution lock belongs to this process."""
    run = Path(run).resolve(strict=True)
    with jobs.locked(run / "execution.lock", wait=False):
        return _run_locked(run, provider)


def _run_locked(run, provider):
    request = jobs.read(run / "request.json")
    job = validate(jobs.read(run / "job.json"), expected_kind="JobConfig")
    image = (run / "source.png").read_bytes()
    if (request["jobSha256"] != sha256(json_bytes(job)).hexdigest()
            or job["input"]["primary"]["sha256"] != sha256(image).hexdigest()):
        raise ValueError("the job input or configuration changed")
    dest = Path(request["destination"])
    if os.path.lexists(dest):
        manifest = dest / "avatar.apex"
        if not manifest.is_file() or jobs.read(manifest).get("runId") != run.name:
            raise FileExistsError(f"project destination already exists: {dest}")
        open_project(dest)
        jobs.atomic_json(run/"result.json", {"status":"complete","project":str(dest),"jobId":job["jobId"]})
        return manifest
    if request["version"] != 1 or request["implementation"] != jobs.fingerprint():
        raise ValueError("generation implementation changed; start a new job")
    attempt = uuid4().hex
    attempt_log = run / "attempts" / attempt
    attempt_log.mkdir(parents=True)
    saved = run / "checkpoint.json"
    entries = jobs.read(saved) if saved.exists() else []
    stages = []
    active = "restore"
    result = {"attempt":attempt, "jobId":job["jobId"], "reusedStages":[]}

    def report(status, **extra):
        state = result | {"status":status, "stage":active, "completedStages":stages.copy()} | extra
        jobs.atomic_json(attempt_log/"result.json", state)
        jobs.atomic_json(run/"result.json", state)

    try:
        with jobs.locked(run/"control.lock", wait=True):
            previous = jobs.read(run/"result.json")["status"]
            if previous != "ready":
                (run/"cancel").unlink(missing_ok=True)
            jobs.check_cancel(run)
            report("running")
        with TemporaryDirectory(prefix=".apex-build-", dir=dest.parent) as temp:
            project = Path(temp).resolve() / "project"
            project.mkdir()
            stages = jobs.restore_prefix(run, project, entries)
            entries = entries[:len(stages)]
            result["reusedStages"] = [s["id"] for s in stages]
            jobs.atomic_json(saved, entries)
            local = provider is None
            for active in jobs.STAGES[len(stages):]:
                report("running")
                jobs.check_cancel(run)
                if active == "input":
                    _input(project, stages, image, job)
                elif active == "decompose":
                    if local:
                        provider = _local_tools()
                        provider.check_cancel = lambda: jobs.check_cancel(run)
                    diagnostics = run/"provider"
                    if diagnostics.exists():
                        diagnostics = attempt_log/"provider"
                    _decompose(project, stages, image, job, provider, diagnostics, run.parent.parent)
                elif active == "rig":
                    if local and provider is None:
                        _rigger_path()
                    _rig(project, stages, job)
                elif active == "preview":
                    _render_preview(project, stages, lambda: jobs.check_cancel(run))
                entries.append(jobs.commit_stage(run, project, stages[-1]))
                jobs.atomic_json(saved, entries)
            active = "publish"
            report("running")
            jobs.check_cancel(run)
            _write(project / "avatar.apex", {"kind":"NativeProject", "schemaVersion":4, "target":"native",
                   "jobId":job["jobId"], "revisionId":stages[2]["configuration"]["revisionId"], "runId":run.name,
                   "stages":stages, "stageHead":{"preview":sha256(json_bytes(stages[-1])).hexdigest()}})
            open_project(project)
            with jobs.locked(run/"control.lock", wait=True):
                jobs.check_cancel(run)
                if os.path.lexists(dest):
                    raise FileExistsError(dest)
                project.rename(dest)
                report("complete", project=str(dest))
    except BaseException as exc:
        report("cancelled" if isinstance(exc, jobs.JobCancelled) else "failed", error=str(exc))
        raise
    return dest / "avatar.apex"


def generate_project(image_png, destination, *, job=None, workspace=None, provider=None):
    run = prepare_job(image_png, destination, job=job, workspace=workspace)
    return run_job(run, provider=provider)
