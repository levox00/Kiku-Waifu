"""Prepare local, separately executable part jobs from a registered Cubism source PSD."""
import json
import re
import shutil
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from psd_tools import PSDImage

from services.generation.cubism_artwork import load_material
from services.inpainting.hair_exposure import backing_request, exclusive_fragment_claims, exposed_hair, moving_reveal
from services.inpainting.cheek_contour import infer_cheek_contour, refine_receivers


def _plane(tile, canvas, x, y):
    plane = Image.new("L", canvas)
    plane.paste(tile.getchannel("A"), (x,y))
    return plane


def _write_job(stage, key, source, source_hash, profile, seed, visible, cover, hidden, caption, placement, *, contour=None):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*",key):
        raise ValueError("Invalid registered part identifier")
    folder = stage/key
    folder.mkdir()
    for label,field in (("visible",visible),("occluder",cover),("hidden",hidden)):
        Image.fromarray(field).save(folder/(label+".png"))
    shutil.copyfile(source,folder/"source.png")
    (folder/"profile.json").write_bytes(profile)
    job = {"source":"source.png","sourceSha256":source_hash,"visible":"visible.png",
           "occluder":"occluder.png","hidden":"hidden.png","profile":"profile.json",
           "seed":(seed+int.from_bytes(sha256(key.encode()).digest()[:4],"big"))%2**32,
           "flatFillGuide":True,"caption":caption}
    if any(field in placement for field in ("blinkLid","mouthSeam","mouthSkin","jawLiftPx")):
        job["excludeOccluderFromReference"] = True
    if "mouthSeam" in placement:
        job["cavityGuide"] = True
        if "paletteSource" in placement:
            job["guideBasis"] = "closed-seam-palette"
    if contour is not None:
        path = folder/"contour-guide.png"
        contour.save(path)
        job["contourGuideSha256"] = sha256(path.read_bytes()).hexdigest()
        job["excludeOccluderFromReference"] = True
    (folder/"job.json").write_text(json.dumps(job,indent=2),encoding="utf-8")
    (folder/"placement.json").write_text(json.dumps(placement,indent=2),encoding="utf-8")


def _eye_backings(imported, source, destination, profile, seed, side, mask):
    eyes = imported.get("eyeGroups",{})
    sides = ("l","r") if side=="both" else (side,)
    if any(s not in eyes for s in sides):
        raise ValueError("No verified separated eye on one or more requested sides")
    jobs = []
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"jobs"
        stage.mkdir()
        for s in sides:
            parts = eyes[s]["parts"]
            receiver = eyes[s]["skinReceiver"]
            cover = np.maximum.reduce([mask(key) for key in parts.values()])
            hidden = cover==255
            if not hidden.any():
                raise ValueError("The indicated eye has no opaque material over the skin")
            placement = {"receiver":receiver,"movesWith":receiver,"coverLayers":list(parts.values()),
                         "blinkLid":parts["upperLid"],"pixelCount":int(hidden.sum())}
            caption = "Continue the adjacent uninterrupted facial skin beneath the eye. Preserve its flat paint, shading and original character palette."
            _write_job(stage,"blink-"+s,source,imported["sourceSha256"],profile,seed,mask(receiver)>0,cover>0,
                       hidden,caption,placement)
            jobs.append(placement)
        manifest = {"sourceSha256":imported["sourceSha256"],"sourcePsdSha256":imported["sha256"],
                    "motion":"blink","jobs":jobs}
        (stage/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
        stage.rename(destination)
    return manifest


def _lash_jobs(artwork, source, imported, destination, profile, seed, side, planes, mask):
    from services.generation.eye_closure import registered_eye
    from services.inpainting.lash_contour import propose
    if side not in ("l","r","both"):
        raise ValueError("Expected a left, right or paired eyelash request")
    groups = imported.get("eyeGroups",{})
    tags = json.loads((artwork/"decomposition/layers.json").read_bytes())["tags"]
    parents = imported.get("fragmentParents",{})
    order = list(planes)
    with Image.open(source) as image:
        drawn = image.convert("RGBA")
    eyes = {}
    for label,group in groups.items():
        parts = group["parts"]
        tiles = {k:(planes[k].bbox,planes[k].topil().convert("RGBA")) for k in parts.values()}
        eyes[label] = registered_eye(tiles,parts,drawn.size,group.get("basis"))
    placements = []
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"jobs"
        stage.mkdir()
        for label in (("l","r") if side=="both" else (side,)):
            opposite = "r" if label=="l" else "l"
            if label not in eyes or opposite not in eyes:
                continue
            receiver = groups[label]["parts"]["upperLid"]
            covers = [k for k in order[order.index(receiver)+1:]
                      if tags.get(parents.get(k,{}).get("sourceLayerId",k))=="front hair"]
            if not covers:
                continue
            hair = np.zeros((drawn.height,drawn.width),dtype=np.uint8)
            for key in covers:
                np.maximum(hair,mask(key),out=hair)
            guess = propose(eyes[label],eyes[opposite],Image.fromarray(hair),drawn)
            if guess is None:
                continue
            hidden = Image.new("1",drawn.size)
            hidden.paste(guess["hidden"],guess["origin"])
            guide = Image.new("RGBA",drawn.size)
            guide.paste(guess["guide"],guess["origin"])
            placement = {"receiver":receiver,"movesWith":receiver,"coverLayers":covers,"pixelCount":guess["pixels"],
                         "estimateHairTransmission":True,"followLashThroughHair":True}
            if guess["bridge"]:
                placement["lashBridge"] = True
            _write_job(stage,"lash-"+label,source,imported["sourceSha256"],profile,seed,mask(receiver)>0,
                       hair>0,np.asarray(hidden),
                       "Extend only the upper eyelash ink under the hair. Follow its tapered stroke, dark local pigment and hand-drawn line weight.",
                       placement,contour=guide)
            placements.append(placement)
        manifest = {"sourceSha256":imported["sourceSha256"],"sourcePsdSha256":imported["sha256"],
                    "motion":"lash-continuation","jobs":placements}
        (stage/"manifest.json").write_text(json.dumps(manifest,indent=2),"utf-8")
        stage.rename(destination)
    return manifest


def prepare_registered_reveal(artwork, moving_id, destination, profile, *, receivers=None, angle=8, seed=42,
                              complete_moving=False, blink=None, mouth=False, jaw_lift=None, lash=None):
    artwork,destination,profile = map(Path,(artwork,destination,profile))
    if type(angle) is not int or not 1 <= angle <= 90:
        raise ValueError("Swing extent must be an integer from 1 to 90 degrees")
    if destination.exists():
        raise FileExistsError(destination)
    if type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError("Invalid local sampling seed")
    profile_bytes = profile.read_bytes()
    weights = json.loads(profile_bytes)
    if not weights.get("expectedFiles") or not weights.get("revision"):
        raise ValueError("Expected a pinned local weight profile")
    info = json.loads((artwork/"artwork.json").read_bytes())["sourceLayers"]
    imported = info["authoringImport"]
    source = artwork/"source.png"
    if sha256(source.read_bytes()).hexdigest()!=info["sourceSha256"]:
        raise ValueError("The original image differs from the registered source")
    if Path(imported["file"]).name!=imported["file"]:
        raise ValueError("Expected an artwork-local PSD")
    psd = artwork/imported["file"]
    if sha256(psd.read_bytes()).hexdigest()!=imported["sha256"]:
        raise ValueError("The selected source PSD differs from its manifest")
    doc = PSDImage.open(psd)
    order = [row["id"] for row in imported["layers"]]
    if len(set(order))!=len(order) or (lash is None and blink is None and not mouth and jaw_lift is None and moving_id not in order):
        raise ValueError("Expected one registered moving fragment")
    planes = dict(zip(order,doc,strict=True))
    def mask(key):
        l = planes[key]
        return np.asarray(_plane(l.topil().convert("RGBA"),doc.size,l.left,l.top))
    if lash is not None:
        if moving_id is not None or blink is not None or mouth or jaw_lift is not None or complete_moving or receivers is not None or angle!=8:
            raise ValueError("Lash continuation requires its own paired-eye request")
        return _lash_jobs(artwork,source,imported,destination,profile_bytes,seed,lash,planes,mask)
    if jaw_lift is not None:
        from services.generation.jaw_contact import jaw_exposure
        group = imported.get("jawContact")
        if (not group or moving_id is not None or blink is not None or mouth or complete_moving
                or receivers is not None or angle != 8):
            raise ValueError("A traced face/neck contact is required for a jaw lift")
        jaw, neck = group["face"], group["neck"]
        cover, skin = mask(jaw), mask(neck)
        hidden = jaw_exposure(group,cover,skin,jaw_lift)
        placement = {"receiver":neck, "occluder":jaw, "jawLiftPx":jaw_lift, "pixelCount":int(hidden.sum())}
        manifest = {"sourceSha256":info["sourceSha256"],"sourcePsdSha256":imported["sha256"],
                    "motion":"jaw-lift","basis":group["basis"],"liftPx":jaw_lift,"jobs":[placement]}
        if not hidden.any():
            raise ValueError("No opaque jaw material covers the traced neck attachment")
        destination.parent.mkdir(exist_ok=True,parents=True)
        with TemporaryDirectory(dir=destination.parent) as temp:
            stage = Path(temp)/"jobs"
            stage.mkdir()
            _write_job(stage,"upper-neck",source,info["sourceSha256"],profile_bytes,seed,skin>0,cover>0,hidden,
                       "Continue the neck skin immediately under the lifted chin. Preserve the adjacent neck shading and paint. Keep the jaw outline on the moving face.",placement)
            (stage/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
            stage.rename(destination)
        return manifest
    if mouth:
        from services.generation.mouth_opening import mouth_backings
        group = imported.get("mouthGroup")
        if (not group or moving_id is not None or blink is not None or complete_moving or
                receivers is not None or angle != 8):
            raise ValueError("An identified closed mouth with separate rims and skin is required")
        parts = group["parts"]
        seam = parts["seam"]
        covers = [key for role,key in parts.items() if role!="seam"]
        cover = np.maximum.reduce([mask(key) for key in covers]) == 255
        visible = mask(seam)>0
        region,cheek = mouth_backings(doc.size,group)
        if not region.any() or np.any((region | cheek) & ~(cover | visible)):
            raise ValueError("Opening extends beyond the registered mouth material")
        # The closed ink is visible on the lips. The new cavity is a separate
        # surface behind that ink, including the pixels occupied by the seam.
        hidden = region
        receiver = group["face"]
        placement = {"receiver":receiver,"movesWith":receiver,"mouthSeam":seam,"paletteSource":seam,
                     "coverLayers":list(parts.values()),"pixelCount":int(hidden.sum())}
        caption = ("Paint the interior of this character's mouth behind its lips as one uninterrupted dark "
                   "recess, following the adjoining mouth ink and the character's flat palette.")
        destination.parent.mkdir(exist_ok=True,parents=True)
        with TemporaryDirectory(dir=destination.parent) as temp:
            stage = Path(temp)/"jobs"
            stage.mkdir()
            _write_job(stage,"mouth-cavity",source,info["sourceSha256"],profile_bytes,seed,
                       visible,hidden,hidden,caption,placement)
            skin = {"receiver":receiver,"movesWith":receiver,"mouthSkin":seam,
                    "coverLayers":list(parts.values()),"pixelCount":int(cheek.sum())}
            _write_job(stage,"mouth-skin",source,info["sourceSha256"],profile_bytes,seed,
                       mask(receiver)>0,cheek,cheek,"Continue the adjacent flat cheek skin at the mouth corners.",skin)
            manifest = {"sourceSha256":info["sourceSha256"],"sourcePsdSha256":imported["sha256"],
                        "basis":"inferred-oral-interior","jobs":[placement,skin]}
            (stage/"manifest.json").write_text(json.dumps(manifest,indent=2))
            stage.rename(destination)
        return manifest
    if blink is not None:
        if moving_id is not None or complete_moving or receivers is not None or angle!=8:
            raise ValueError("Eye closure uses its registered eye parts and skin receiver")
        return _eye_backings(imported,source,destination,profile_bytes,seed,blink,mask)
    moving = mask(moving_id)
    angles = list(range(-angle,angle+1))
    exposed,pivot = exposed_hair(moving,angles)
    parents = imported["fragmentParents"]
    def parent(key):
        return parents.get(key,{}).get("sourceLayerId",key)
    candidates = [k for k in order[:order.index(moving_id)]
                  if k not in ("unresolved","inferred-backdrop") and parent(k)!=parent(moving_id)
                  and parents.get(k,{}).get("selection")!="residual"]
    provider_size,layers = load_material(artwork/"decomposition")
    predictions = {key:(name,box,tile) for key,name,box,tile in layers}
    candidates = [k for k in candidates if parent(k) in predictions]
    if receivers is not None:
        if complete_moving:
            raise ValueError("--behind selects stationary receivers; a moving completion has its own receiver")
        if not set(receivers)<=set(candidates):
            raise ValueError("A requested receiver is missing or is not behind this part")
        candidates = [k for k in candidates if k in receivers]
    registration = np.asarray(info["sourceToProvider"],dtype=float)
    if (registration.shape != (3,3) or not np.isfinite(registration).all()
            or not np.allclose(registration[2], (0,0,1))
            or np.linalg.matrix_rank(registration[:2,:2]) != 2):
        raise ValueError("Invalid source-to-provider registration")
    mapping = tuple(registration[:2].ravel())
    uncertain = mask("unresolved")>0 if "unresolved" in planes else np.zeros(doc.size[::-1],bool)
    assigned = np.zeros_like(uncertain)
    disputed = np.zeros_like(uncertain)
    occlusion = moving
    def prediction_for(owner):
        name, box, tile = predictions[owner]
        registered = _plane(tile,provider_size,box["x"],box["y"]).transform(
            doc.size,Image.Transform.AFFINE,mapping,Image.Resampling.BILINEAR)
        return name, np.asarray(registered)
    contour,face_key = None,None
    if not complete_moving and receivers is None:
        named = {role:[k for k in candidates if predictions[parent(k)][0]==role]
                 for role in ("face","ears")}
        if len(named["face"])==len(named["ears"])==1:
            face_key = named["face"][0]
            with Image.open(source) as image:
                contour = infer_cheek_contour(image,mask(face_key)>0,mask(named["ears"][0])>0,moving==255)

    def available_receivers():
        # Retain underlying alternatives before resolving the reconstructed edge.
        eligible = []
        for owner, siblings in groupby(reversed(candidates), key=parent):
            name, alpha = prediction_for(owner)
            support = {}
            for key in siblings:
                visible = mask(key) > 0
                support[key] = backing_request(exposed,moving,visible,alpha,uncertain)
            front_of = {key:parents[key]["inferredInFrontOf"] for key in support
                        if parents.get(key,{}).get("depthEvidence")=="visible-stroke-junction"}
            unique, ambiguous = exclusive_fragment_claims(support,front_of)
            disputed[:] |= ambiguous & ~assigned
            for key, region in unique.items():
                hidden = region & ~(assigned | disputed)
                if hidden.any():
                    assigned[:] |= hidden
                    if contour is None:
                        yield key,name,hidden
                if contour is not None and (hidden.any() or key==face_key or region[contour.rows].any()):
                    eligible.append((key,name,region[contour.rows] & ~disputed[contour.rows],hidden))
        if contour is not None:
            refine_receivers(eligible,face_key,contour)
        for key,name,_,hidden in eligible:
            if hidden.any():
                yield key,name,hidden
    if complete_moving:
        occlusion = np.zeros_like(moving)
        for key in order[order.index(moving_id)+1:]:
            if key not in ("unresolved","inferred-backdrop"):
                np.maximum(occlusion, mask(key), out=occlusion)
        name, prediction = prediction_for(parent(moving_id))
        exposed, hidden = moving_reveal(moving,occlusion,prediction,uncertain,angles,pivot)
        assigned[:] = hidden
        requests = [(moving_id,name,hidden)] if hidden.any() else []
    else:
        requests = available_receivers()
    jobs = []
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"jobs"
        stage.mkdir()
        for key, name, hidden in requests:
            caption = f"Continue the adjacent {name} where the moving part uncovers it. Match the nearby character's original colors, contours and linework."
            placement = {"receiver":key,"pixelCount":int(hidden.sum()),"pivot":pivot,"angles":angles}
            if complete_moving:
                placement["movesWith"] = moving_id
                placement["coverLayers"] = [s for s in order[order.index(moving_id)+1:]
                                           if s not in ("unresolved","inferred-backdrop")]
                caption = f"Continue the visible {name} behind the overlapping outline. Match its interior paint and existing linework as this piece swings out."
            else:
                placement["occluder"] = moving_id
            guide = contour.guide if contour is not None and key==face_key else None
            if guide is not None:
                placement["contourBasis"] = "visible-ear-attachment-and-jaw"
            _write_job(stage,key,source,info["sourceSha256"],profile_bytes,seed,mask(key)>0,occlusion>0,
                       hidden,caption,placement,contour=guide)
            jobs.append(placement)
        manifest = {"sourceSha256":info["sourceSha256"],"sourcePsdSha256":imported["sha256"],
                    "moving":moving_id,"extent":angle,"pivot":pivot,"candidatePixels":int(exposed.sum()),
                    "unallocatedPixels":int((exposed&~assigned).sum()),
                    "ambiguousSiblingPixels":int(disputed.sum()),"jobs":jobs}
        (stage/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
        stage.rename(destination)
    return manifest
