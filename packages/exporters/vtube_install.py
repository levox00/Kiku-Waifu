"""Install the resources named by a Cubism model3 export for VTube Studio to index."""
import json
import math
import os
import shutil
from hashlib import file_digest, sha256
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

# Smallest transition stored by VTS for an authored, immediate animation hotkey.
APEX_ANIMATION_HOTKEY_FADE_SECONDS = 0.01


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _resource(directory, name):
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor:
        raise ValueError(f"Expected a relative Cubism resource path: {name!r}")
    path = directory
    for part in name.replace("\\", "/").split("/"):
        if part in ("", ".", "..") or ":" in part or part.rstrip(" .") != part:
            raise ValueError(f"Invalid Cubism resource path: {name}")
        path /= part
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Linked Cubism resource: {name}")
    if not path.is_file() or not path.resolve().is_relative_to(directory):
        raise ValueError(f"Missing Cubism resource: {name}")
    return path


def _references(document):
    refs = document.get("FileReferences") if isinstance(document, dict) else None
    if not isinstance(refs, dict) or document.get("Version") != 3:
        raise ValueError("Expected Cubism model3 Version 3 with FileReferences")
    if not isinstance(refs.get("Textures"), list) or not refs["Textures"] or not refs.get("Moc"):
        raise ValueError("Cubism export requires a MOC3 and at least one texture")
    extras = refs.keys() - {"Moc","Textures","Physics","Pose","UserData","DisplayInfo","MotionSync","Expressions","Motions"}
    if extras:
        raise ValueError(f"Unrecognized Cubism file references: {sorted(extras)}")
    yield refs["Moc"]
    yield from refs["Textures"]
    for key in ("Physics","Pose","UserData","DisplayInfo","MotionSync"):
        if refs.get(key):
            yield refs[key]
    motions = refs.get("Motions", {})
    if not isinstance(motions, dict):
        raise ValueError("Expected Cubism motion groups")
    for group in [refs.get("Expressions", []), *motions.values()]:
        if not isinstance(group, list):
            raise ValueError("Expected a list of Cubism expressions or motions")
        for entry in group:
            if not isinstance(entry, dict) or "File" not in entry:
                raise ValueError("Missing File in a Cubism expression or motion")
            yield entry["File"]
            if entry.get("Sound"):
                yield entry["Sound"]


def _apex_bindings(setup_path, model_name, display_info):
    """Rebind the tracking, icon and actions of a portable APEX setup to a Cubism export."""
    setup_path = Path(setup_path).absolute()
    root = setup_path.parent.resolve(strict=True)
    config = json.loads(_resource(root, setup_path.name).read_bytes())
    fields = {"Version", "Name", "ModelID", "FileReferences", "ParameterSettings", "Hotkeys"}
    if not isinstance(config, dict) or set(config) != fields or config["Version"] != 1:
        raise ValueError("Choose the original APEX .vtube.json export with portable tracking and hotkeys")
    if not setup_path.name.lower().endswith(".vtube.json") or not isinstance(config["Name"], str):
        raise ValueError("Expected an APEX VTube Studio setup")
    refs = config["FileReferences"]
    if not isinstance(refs, dict) or set(refs) - {"Model", "Icon", "IdleAnimation", "IdleAnimationWhenTrackingLost"}:
        raise ValueError("Unsupported VTS file references")
    if not isinstance(config["ParameterSettings"], list) or not isinstance(config["Hotkeys"], list):
        raise ValueError("Expected APEX tracking and hotkey lists")
    assets = {}

    def include(name, suffix):
        source = _resource(root, name)
        if not source.name.lower().endswith(suffix):
            raise ValueError(f"Unexpected VTS resource type: {name}")
        data = source.read_bytes()
        assets[source.relative_to(root).as_posix()] = (source, sha256(data).hexdigest())
        return data

    output_ids = set()
    part_ids = {row["Id"] for row in display_info.get("Parts", [])}

    def include_motion(name):
        motion = json.loads(include(name, ".motion3.json"))
        if not isinstance(motion, dict) or motion.get("Version") != 3 or not isinstance(motion.get("Curves"), list):
            raise ValueError(f"Invalid parameter motion: {name}")
        for curve in motion["Curves"]:
            if not isinstance(curve, dict) or not isinstance(curve.get("Id"), str):
                raise ValueError(f"Invalid curve in {name}")
            target, ident = curve["Target"], curve["Id"]
            if target == "Parameter":
                output_ids.add(ident)
            elif target == "PartOpacity" and ident not in part_ids:
                raise ValueError(f"Part missing from Cubism export: {ident}")
            elif target not in ("PartOpacity", "Model"):
                raise ValueError(f"Unsupported motion target in {name}: {target}")

    if refs.get("Icon"):
        include(refs["Icon"], ".png")
    for key in ("IdleAnimation", "IdleAnimationWhenTrackingLost"):
        if refs.get(key):
            include_motion(refs[key])
    output_ids.update(row["OutputLive2D"] for row in config["ParameterSettings"])
    hotkeys = config["Hotkeys"]
    if len({h["HotkeyID"] for h in hotkeys}) != len(hotkeys):
        raise ValueError("Duplicate hotkey in source setup")
    for hotkey in hotkeys:
        action, file = hotkey["Action"], hotkey["File"]
        if action == "TriggerAnimation":
            include_motion(file)
            # VTS applies a separate hotkey fade and stores a minimum of 10 ms.
            fade = hotkey.setdefault("FadeSecondsAmount", APEX_ANIMATION_HOTKEY_FADE_SECONDS)
            if type(fade) not in (int, float) or not math.isfinite(fade) or fade < 0:
                raise ValueError("Invalid animation hotkey fade")
        elif action == "ToggleExpression":
            expression = json.loads(include(file, ".exp3.json"))
            output_ids.update(p["Id"] for p in expression["Parameters"])
        else:
            raise ValueError(f"Unsupported APEX hotkey action: {action}")
    missing = output_ids - {row["Id"] for row in display_info["Parameters"]}
    if missing:
        raise ValueError(f"Parameters missing from Cubism export: {sorted(missing)}")
    config["Name"] = model_name[:-len(".model3.json")]
    refs["Model"] = model_name
    return config, assets


def install_cubism(model, models, *, apex_setup=None):
    """Return a receipt. Reuse an identical revision alongside VTS-owned settings."""
    model = Path(model).absolute()
    models = Path(models).resolve(strict=True)
    if not models.is_dir() or not model.name.lower().endswith(".model3.json"):
        raise ValueError("Choose a model3.json file and the existing VTube Studio model directory")
    source = model.parent.resolve(strict=True)
    manifest = _resource(source, model.name)
    data = manifest.read_bytes()
    document = json.loads(data)
    paths = {_resource(source,n) for n in _references(document)}
    resources = {p.relative_to(source).as_posix():p for p in paths}
    resources[model.name] = manifest
    files = {name:_digest(path) for name,path in resources.items()}
    files[model.name] = sha256(data).hexdigest()
    config = None
    if apex_setup is not None:
        display = document["FileReferences"].get("DisplayInfo")
        if not display:
            raise ValueError("Export Cubism DisplayInfo (.cdi3.json) to validate the APEX parameter bindings")
        display_path = _resource(source, display)
        display_bytes = display_path.read_bytes()
        if sha256(display_bytes).hexdigest() != files[display_path.relative_to(source).as_posix()]:
            raise ValueError("Cubism parameter inventory changed during installation")
        config, extra = _apex_bindings(apex_setup, model.name, json.loads(display_bytes))
        existing_names = {n.casefold():n for n in resources}
        for name, (path, expected) in extra.items():
            prior = existing_names.get(name.casefold())
            if prior is not None and (prior != name or files[prior] != expected):
                raise ValueError(f"APEX resource conflicts with Cubism export: {name}")
            existing_names[name.casefold()] = name
            resources.setdefault(name, path)
            files[name] = expected
    identity = files if config is None else [files, config]
    revision = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    binding = {}
    if config is not None:
        config["ModelID"] = revision[:32]
        for hotkey in config["Hotkeys"]:
            hotkey["HotkeyID"] = sha256((revision + "/" + hotkey["HotkeyID"]).encode()).hexdigest()[:32]
        config_name = config["Name"] + ".vtube.json"
        if config_name.casefold() in {name.casefold() for name in resources}:
            raise ValueError("Cubism resource conflicts with VTS configuration name")
        binding = {"config":config_name, "modelID":config["ModelID"]}
    dest = models / ("APEX-" + model.name[:-len(".model3.json")][:40] + "-" + revision[:16])
    if not os.path.lexists(dest):
        # Stage outside Live2DModels so the application cannot index a partial copy.
        with TemporaryDirectory(prefix="apex-vts-", dir=models.parent) as temp:
            staged = Path(temp)/dest.name
            staged.mkdir()
            for name,digest in files.items():
                target = staged/name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(resources[name],target)
                if _digest(target) != digest:
                    raise ValueError(f"Cubism export changed during installation: {name}")
            if config is not None:
                (staged / config_name).write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            try:
                staged.rename(dest)
            except OSError:
                if not dest.is_dir():
                    raise
    if dest.is_symlink() or dest.is_junction() or not dest.is_dir():
        raise ValueError("Unexpected VTube Studio installation directory")
    for name,digest in files.items():
        if _digest(_resource(dest,name)) != digest:
            raise ValueError(f"Installed file differs from the original Cubism export: {name}")
    if config is not None:
        installed_config = json.loads(_resource(dest, config_name).read_bytes())
        if installed_config.get("ModelID") != config["ModelID"] or installed_config.get("FileReferences", {}).get("Model") != model.name:
            raise ValueError("Installed VTS model identity differs")
    return {"installed":str(dest),"revision":revision,"model":model.name,"files":dict(sorted(files.items())), **binding}
