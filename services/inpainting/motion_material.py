"""Prepare and complete motion-dependent PSD materials from the generator's own cuts."""
import json
import os
import shutil
import sys
from hashlib import file_digest, sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZIP_STORED

from services.generation import jobs
from services.generation.layer_cache import cache_key
from services.inpainting.assemble import assemble
from services.inpainting.registered_reveal import prepare_registered_reveal


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESEARCH = Path(os.environ.get("KIKU_RESEARCH", ROOT / "research")).expanduser().resolve()
PROFILE = HERE/"flux-int8.json"
OUTPUTS = ("receipt.json","extension.png","prediction.png","visible.png")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


class LocalFlux:
    def __init__(self):
        self.profile = json.loads(PROFILE.read_bytes())
        root = Path(os.environ.get("APEX_MODEL_DIR") or RESEARCH/"weights")
        self.weights = root/self.profile["weightDirectory"]
        self.tokenizer = root/self.profile["tokenizerDirectory"]
        checkout = RESEARCH/"upstream/flux3-klein"
        if (checkout/"SOURCE_REVISION").read_text().strip() != self.profile["sourceRevision"]:
            raise ValueError(f"Unbekannter FLUX-Quellstand in {checkout}")
        files = {self.weights/name:meta["sha256"] for name,meta in self.profile["expectedFiles"].items()}
        files.update({self.tokenizer/name:value for name,value in self.profile["tokenizerSha256"].items()})
        for path,expected in files.items():
            if not path.is_file():
                raise FileNotFoundError(f"Lokales FLUX-INT8-Profil unvollständig. Datei fehlt: {path}")
            if digest(path) != expected:
                raise ValueError(f"FLUX-Prüfsumme stimmt nicht: {path}")
        modules = [HERE/name for name in ("complete_part.py","convrot.py","part_views.py")]
        modules.extend(sorted((checkout/"src/flux3").glob("*.py")))
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("Das installierte FLUX-INT8-Profil benötigt eine lokale CUDA-GPU.")
        device = torch.cuda.get_device_properties(torch.cuda.current_device())
        self.runtime_key = cache_key({"code":[digest(p) for p in modules],
                                      "device":[device.name,device.major,device.minor,torch.version.cuda],
                                      "versions":{k:version(k) for k in ("torch","transformers","Pillow","scipy","numpy","safetensors","accelerate")}})

    def run(self, request, result):
        from services.inpainting.complete_part import run
        run(request/"job.json",self.weights,self.tokenizer,result,checked_profile=self.profile)


def plan_surfaces(artwork, destination, seed, *, lash_continuation=False):
    source = json.loads((artwork/"artwork.json").read_bytes())["sourceLayers"]["authoringImport"]
    sides = source.get("eyeGroups",{})
    missing, actions = [], []
    for side in ("l","r"):
        if side in sides:
            actions.append((f"blink-{side}",None,{"blink":side}))
        else:
            missing.append(f"blink-{side}")
    if lash_continuation:
        actions.append(("lash-continuation",None,{"lash":"both"}))
    if source.get("mouthGroup"):
        actions.append(("mouth",None,{"mouth":True}))
    else:
        missing.append("mouth")
    if source.get("jawContact"):
        actions.append(("jaw-lift",None,{"jaw_lift":source["jawContact"]["proposedLiftPx"]}))
    else:
        missing.append("jaw-lift")
    tags = json.loads((artwork/"decomposition/layers.json").read_bytes())["tags"]
    fragments = source.get("fragmentParents",{})
    behind = {p["inferredInFrontOf"] for p in fragments.values() if p.get("depthEvidence")=="visible-stroke-junction"}
    for row in source["layers"]:
        ident = row["id"]
        part = fragments.get(ident,{})
        if part.get("selection") != "visible-paint-field":
            continue
        kind = tags.get(part["sourceLayerId"])
        box = row["bounds"]
        if kind=="front hair" and box["height"] >= 1.5*box["width"]:
            actions.append(("swing-"+ident,ident,{}))
        elif kind=="back hair" and ident in behind and box["height"]>box["width"]:
            actions.append(("swing-"+ident,ident,{"complete_moving":True}))
    if not any(moving for _,moving,_ in actions):
        missing.append("hair-swing")
    destination.mkdir(parents=True)
    tasks, observations = [], []
    for action,moving,options in actions:
        target = destination/action
        report = prepare_registered_reveal(artwork,moving,target,PROFILE,seed=seed,**options)
        requests = sorted(p.parent for p in target.glob("*/job.json"))
        if not requests and action!="lash-continuation":
            missing.append(action)
        tasks.extend(requests)
        observations.append({"action":action,"requests":len(requests),
                             **{k:report[k] for k in ("unallocatedPixels","ambiguousSiblingPixels") if k in report}})
    return tasks,{"missing":missing,"actions":observations}


def _restore(entry, key, result):
    if not entry.is_file():
        return False
    with TemporaryDirectory(dir=result.parent) as temp:
        stage = Path(temp)/"restored"
        stage.mkdir()
        try:
            with ZipFile(entry) as archive:
                if sorted(archive.namelist()) != sorted((*OUTPUTS,"cache.json")):
                    return False
                if any(member.compress_type != ZIP_STORED for member in archive.infolist()):
                    return False
                if archive.getinfo("cache.json").file_size > 8192:
                    return False
                manifest = json.loads(archive.read("cache.json"))
                if manifest["key"]!=key:
                    return False
                for name in OUTPUTS:
                    with archive.open(name) as source, (stage/name).open("wb") as target:
                        shutil.copyfileobj(source,target)
                    if digest(stage/name)!=manifest["files"][name]:
                        return False
        except (BadZipFile,EOFError,ValueError,TypeError,KeyError):
            return False
        stage.rename(result)
    return True


def complete_request(engine, request, result, cache):
    # Sampling also depends on the masks. Old part requests with the same
    # caption, source and seed can legitimately describe different cut edges.
    inputs = {f.name:digest(f) for f in request.iterdir() if f.is_file()}
    key = cache_key({"inputs":inputs,"runtime":engine.runtime_key})
    cache.mkdir(parents=True,exist_ok=True)
    result.parent.mkdir(parents=True,exist_ok=True)
    entry = cache/(key+".zip")
    with jobs.locked(cache/(key+".lock"),wait=True):
        if _restore(entry,key,result):
            return "reused"
        engine.run(request,result)
        with TemporaryDirectory(dir=cache) as temp:
            staged = Path(temp)/"part.zip"
            with ZipFile(staged,"w",compression=ZIP_STORED) as archive:
                hashes = {}
                for name in OUTPUTS:
                    data = (result/name).read_bytes()
                    hashes[name] = sha256(data).hexdigest()
                    archive.writestr(name,data)
                archive.writestr("cache.json",json.dumps({"key":key,"files":hashes}))
            staged.replace(entry)
    return "generated"


def prepare_motion_material(artwork, engine, cache, seed, *, lash_continuation=False):
    """Runs inside the generating job's private output; publication is atomic in generate_artwork."""
    tasks,coverage = plan_surfaces(artwork,artwork/"motion-parts",seed,lash_continuation=lash_continuation)
    pairs = []
    runs = []
    for index,request in enumerate(tasks,1):
        name = {"blink-l":"Haut am linken Auge","blink-r":"Haut am rechten Auge",
                "lash-l":"Verdeckte linke Wimper","lash-r":"Verdeckte rechte Wimper",
                "mouth-cavity":"Mundinnenraum","mouth-skin":"Haut an den Mundwinkeln",
                "upper-neck":"Hals unter der Kinnkante"}.get(request.name,"Material bei Haarbewegung")
        print(f"APEX_MATERIAL FLUX INT8 · {index}/{len(tasks)} · {name}",file=sys.stderr,flush=True)
        result = request/"result"
        status = complete_request(engine,request,result,cache)
        pairs.append((request,result))
        runs.append({"request":request.relative_to(artwork).as_posix(),"status":status})
    directory = artwork/"cubism"
    manifest_path = assemble(artwork,pairs,directory)
    manifest = json.loads(manifest_path.read_bytes())
    from services.generation.eye_closure import export_blink
    from services.generation.mouth_pose import export_mouth
    sides = manifest.get("eyeGroups",{})
    if sides:
        guide = export_blink(directory,"both" if len(sides)==2 else next(iter(sides)),directory/"blink")
        coverage["blinkGuide"] = guide.relative_to(directory).as_posix()
    if manifest.get("mouthGroup"):
        export_mouth(directory,directory/"mouth")
    if any("jawLiftPx" in binding for binding in manifest["bindings"]):
        from services.generation.jaw_pose import UnsupportedJawSpan, export_jaw
        try:
            guide = export_jaw(directory,directory/"jaw")
            coverage["jawGuide"] = guide.relative_to(directory).as_posix()
        except UnsupportedJawSpan:
            coverage["missing"].append("jaw-warp")
    coverage.update({"parts":runs,"sourceSha256":manifest["sourceSha256"],"importSha256":manifest["import"]["sha256"],
                     "visibleAndInferredLayers":len(manifest["import"]["layers"]),"completedSurfaces":len(pairs)})
    (directory/"motion-material.json").write_text(json.dumps(coverage,indent=2),encoding="utf-8")
    return {"import":"cubism/"+manifest["import"]["file"],"material":"cubism/"+manifest["material"]["file"],
            "report":"cubism/motion-material.json","completedSurfaces":len(pairs),"missing":coverage["missing"]}
