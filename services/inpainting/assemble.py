"""Reopen registered cuts and assemble completed local part jobs for Cubism authoring."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from psd_tools import PSDImage

from services.generation.cubism_artwork import write_layers
from services.generation.psd_parts import part_folders
from services.inpainting.part_views import local_views,load_contour_guide


def _read(path):
    return json.loads(path.read_bytes())


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _binary(path, size):
    with Image.open(path) as image:
        values = np.asarray(image.convert("L"))
        if image.size != size or not np.isin(values, (0,255)).all():
            raise ValueError(f"Unregistered or nonbinary selection in {path.name}")
    return values != 0


def assemble(artwork, patches, destination, *, shared_profile=None):
    artwork, destination = Path(artwork), Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    source_info = _read(artwork/"artwork.json")["sourceLayers"]
    info = source_info["authoringImport"]
    source_hash = _digest(artwork/"source.png")
    if source_hash != source_info["sourceSha256"] or source_hash != info["sourceSha256"]:
        raise ValueError("Source revisions differ")
    if Path(info["file"]).name != info["file"] or _digest(artwork/info["file"]) != info["sha256"]:
        raise ValueError("Import PSD revision differs")
    with Image.open(artwork/"source.png") as original:
        source = original.convert("RGBA")
    doc = PSDImage.open(artwork/info["file"])
    layers = {}
    for row,layer in zip(info["layers"],doc,strict=True):
        tile = layer.topil().convert("RGBA")
        if row["name"] != layer.name or row["id"] in layers:
            raise ValueError("Ambiguous PSD layer identity")
        layers[row["id"]] = (row["id"],row["name"],row["bounds"],tile)
    order = list(layers)
    def alpha(key):
        _, _, bounds, tile = layers[key]
        result = Image.new("L",source.size)
        result.paste(tile.getchannel("A"),(bounds["x"],bounds["y"]))
        return np.asarray(result)
    additions, originals, bindings = {}, {}, []
    for record in info.get("hiddenEars", []):
        ident = record["id"]
        _, _, bounds, tile = layers[ident]
        remaining = alpha(ident) > 0
        if (ident in originals or record["basis"] != "occluded-provider-paint"
                or int(remaining.sum()) != record["estimatedPixels"]):
            raise ValueError("Invalid hidden ear material")
        for cover in record["coveredBy"]:
            if order.index(cover) <= order.index(ident):
                raise ValueError("Ear cover must be in front of inferred paint")
            remaining &= alpha(cover) != 255
        if remaining.any():
            raise ValueError("Hidden ear material is exposed")
        originals[ident] = Image.new("RGBA", source.size)
        originals[ident].paste(tile, (bounds["x"], bounds["y"]))
    if "noseGroup" in info:
        # A local skin estimate is already under the nose in the import PSD.
        # Reusing the flat source here would put the ink back on the backing.
        nose = info["noseGroup"]
        ident = nose["backing"]
        _, _, bounds, tile = layers[ident]
        if not np.array_equal(alpha(ident), alpha(nose["mark"])) or order.index(ident) >= order.index(nose["mark"]):
            raise ValueError("Nose backing must be covered by its registered mark")
        originals[ident] = Image.new("RGBA", source.size)
        originals[ident].paste(tile, (bounds["x"], bounds["y"]))
    allocated = {}
    optical_lashes = []
    swept_eyes = {}
    for request, result in patches:
        request, result = Path(request), Path(result)
        job = _read(request/"job.json")
        receipt = _read(result/"receipt.json")
        placement = _read(request/"placement.json")
        profile = request/"profile.json"
        if not profile.is_file() and shared_profile is not None:
            profile = shared_profile
        if (receipt["jobSha256"] != _digest(request/"job.json") or receipt["inputSha256"] != source_hash
                or job["sourceSha256"] != source_hash or receipt["outputSha256"] != _digest(result/"prediction.png")
                or receipt["seed"] != job["seed"] or receipt["profileRevision"] != _read(profile)["revision"]):
            raise ValueError("Completion and request revisions differ")
        for key in ("hidden","visible","occluder"):
            if job[key] != key+".png":
                raise ValueError("Expected registered per-part masks")
        contour = load_contour_guide(job,request,source.size)
        receiver = placement["receiver"]
        if receiver not in layers:
            raise ValueError("The receiving part is missing from this PSD")
        if "movesWith" in placement:
            if placement["movesWith"] != receiver:
                raise ValueError("Moving extension must follow its receiver")
            covers = placement["coverLayers"]
        else:
            covers = [placement["occluder"]]
        if not covers or any(k not in order[order.index(receiver)+1:] for k in covers):
            raise ValueError("Cover must be in front of the receiver")
        hidden = _binary(request/"hidden.png",source.size)
        visible = _binary(request/"visible.png",source.size)
        occluder = _binary(request/"occluder.png",source.size)
        receiving_alpha = alpha(receiver)
        palette = placement.get("paletteSource")
        if palette is not None:
            mouth = info.get("mouthGroup",{})
            if (job.get("guideBasis") != "closed-seam-palette" or job.get("cavityGuide") is not True or
                    palette != mouth.get("parts",{}).get("seam") or palette != placement.get("mouthSeam") or
                    not np.array_equal(visible,alpha(palette)>0)):
                raise ValueError("Mouth palette seed differs from the original visible seam")
        elif np.any(visible & (receiving_alpha == 0)):
            # Old jobs can predate a finer visible cut. Reuse only if the
            # cropped conditioning images actually sent to FLUX are identical.
            params = (source.convert("RGB"), hidden, occluder)
            opts = {"flat_fill":job.get("flatFillGuide") is True,"cavity_guide":job.get("cavityGuide") is True,"contour":contour}
            old = local_views(params[0],visible,*params[1:],**opts)
            new = local_views(params[0],receiving_alpha>0,*params[1:],**opts)
            if old[0] != new[0] or any(a.tobytes()!=b.tobytes() for a,b in zip(old[1:],new[1:],strict=True)):
                raise ValueError(f"{receiver}: changed source cut requires a new material completion")
        cover = np.zeros_like(receiving_alpha)
        for key in covers:
            np.maximum(cover,alpha(key),out=cover)
        if "jawLiftPx" in placement:
            from services.generation.jaw_contact import jaw_exposure
            contact = info.get("jawContact", {})
            if (receiver != contact.get("neck") or covers != [contact.get("face")] or
                    not np.array_equal(hidden,jaw_exposure(contact,cover,receiving_alpha,placement["jawLiftPx"]))):
                raise ValueError("Neck backing differs from the traced jaw movement")
        if (not hidden.any() or int(hidden.sum()) != receipt["hiddenPixels"]
                or int(hidden.sum()) != placement["pixelCount"] or np.any(hidden & ~occluder)
                or np.any(hidden & ((cover != 255) | (receiving_alpha != 0)))
                or (palette is None and np.any(visible & occluder))):
            raise ValueError("Completion cannot be placed behind the registered opaque cover")
        prior = allocated.setdefault(receiver,np.zeros_like(hidden))
        if (prior & hidden).any():
            raise ValueError("Two completions claim the same pixels on one part")
        prior |= hidden
        with Image.open(result/"prediction.png") as raw, Image.open(result/"extension.png") as extension:
            prediction = raw.convert("RGBA")
            patch = extension.convert("RGBA")
        if patch.size != source.size or prediction.size != source.size:
            raise ValueError("Completion canvas differs from input")
        masked = Image.composite(prediction,Image.new("RGBA",source.size),Image.fromarray(hidden))
        if masked.tobytes() != patch.tobytes() or not (np.asarray(patch.getchannel("A"))[hidden] == 255).all():
            raise ValueError("Completion pixels differ from the masked prediction")
        # Re-running FLUX should replace the same editable part on PSD reimport.
        origin = placement.get("occluder")
        driver = placement.get("blinkLid")
        seam = placement.get("mouthSeam")
        lip_skin = placement.get("mouthSkin")
        if lip_skin is not None:
            mouth = info.get("mouthGroup",{})
            parts = mouth.get("parts",{})
            if (driver is not None or origin is not None or seam is not None or receiver != mouth.get("face") or
                    parts.get("seam") != lip_skin or set(covers) != set(parts.values())):
                raise ValueError("Mouth corner backing does not match the indicated face")
        if seam is not None:
            mouth = info.get("mouthGroup",{})
            parts = mouth.get("parts",{})
            expected_receiver = seam if palette is None else mouth.get("face")
            expected_covers = set(parts.values()) - ({seam} if palette is None else set())
            if (driver is not None or origin is not None or expected_receiver != receiver or parts.get("seam") != seam or
                    set(covers) != expected_covers):
                raise ValueError("Cavity does not match the indicated mouth surfaces")
        if driver is not None and (driver not in covers or not any(
                group["parts"]["upperLid"]==driver and group["skinReceiver"]==receiver
                for group in info.get("eyeGroups",{}).values())):
            raise ValueError("Blink backing does not match the indicated eye group")
        kind = ["blink",driver] if driver is not None else origin
        if lip_skin is not None:
            kind = ["mouthSkin",lip_skin]
        subject = [receiver, ["mouth",seam] if seam is not None else kind]
        ident = "hidden-" + sha256(json.dumps(subject).encode()).hexdigest()[:12]
        if ident in originals:
            raise ValueError("Combine masks for the same receiving part and movement into one job")
        layer_source = prediction
        if "jawLiftPx" in placement:
            # Separate textures meet here. Bilinear filtering of two touching
            # alpha edges reveals the background unless the lower layer extends
            # one sample underneath the opaque owner. Use its actual paint.
            overlap = np.zeros_like(hidden)
            overlap[1:] = hidden[:-1] & (receiving_alpha[1:] == 255)
            sample_mask = Image.fromarray(overlap).convert("L")
            _, _, box, receiver_tile = layers[receiver]
            samples = Image.new("RGBA",source.size)
            samples.paste(receiver_tile,(box["x"],box["y"]))
            patch.paste(samples,mask=sample_mask)
            layer_source = Image.composite(samples,prediction,sample_mask)
        x,y,r,b = patch.getbbox()
        name = (f"{layers[receiver][1]} - under {layers[origin][1]}" if origin is not None
                else f"{layers[receiver][1]} - concealed")
        if driver is not None:
            name = f"{layers[receiver][1]} - beneath {layers[driver][1]}"
        if seam is not None:
            name = "mouth interior - inferred"
        if lip_skin is not None:
            name = "face - beneath mouth corners"
        additions.setdefault(receiver,[]).append((ident,name,{"x":x,"y":y,"width":r-x,"height":b-y},
                                                 patch.crop((x,y,r,b))))
        originals[ident] = layer_source
        if placement.get("estimateHairTransmission") is True:
            if not any(group["parts"].get("upperLid")==receiver for group in info.get("eyeGroups",{}).values()):
                raise ValueError("A hair transmission estimate requires a registered upper lash")
            optical_lashes.append((ident,covers))
            if placement.get("followLashThroughHair") is True:
                swept_eyes[ident] = next(g for g in info["eyeGroups"].values() if g["parts"].get("upperLid")==receiver)
        bindings.append({"id":ident,"movesWith":receiver,"coverLayers":covers,"jobSha256":receipt["jobSha256"],
                         "predictionSha256":receipt["outputSha256"]})
        if ident in swept_eyes:
            bindings[-1]["projectLash"] = True
            if placement.get("lashBridge") is True:
                bindings[-1]["lashBridge"] = True
        if driver is not None:
            bindings[-1]["blinkLid"] = driver
        if seam is not None:
            bindings[-1]["mouthSeam"] = seam
            if palette is not None:
                bindings[-1]["paletteSource"] = palette
        if lip_skin is not None:
            bindings[-1]["mouthSkin"] = lip_skin
        if "jawLiftPx" in placement:
            bindings[-1]["jawLiftPx"] = placement["jawLiftPx"]
            bindings[-1]["receiverOverlapPixels"] = int(overlap.sum())
    ordered = []
    for key,layer in layers.items():
        ordered.extend(additions.get(key,[]))
        ordered.append(layer)
    if optical_lashes:
        from services.inpainting.hair_glaze import apply_lash_glazes
        bindings.extend(apply_lash_glazes(ordered,optical_lashes,source,originals,swept_eyes))
    rebuilt = Image.new("RGBA",source.size)
    for _,_,bounds,tile in ordered:
        rebuilt.alpha_composite(tile,(bounds["x"],bounds["y"]))
    if rebuilt.tobytes() != source.tobytes():
        raise ValueError("Assembled neutral pixels differ from the original")
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"cubism"
        stage.mkdir()
        folders = part_folders(ordered,source_info,bindings)
        imported = write_layers(source.size,ordered,stage/"APEX-Import.psd",folder_paths=folders)
        material = write_layers(source.size,ordered,stage/"APEX-Material.psd",editable_source=source,
                                source_overrides=originals,folder_paths=folders)
        output = {"sourceSha256":source_hash,"basePsdSha256":info["sha256"],"bindings":bindings,
                  "fragmentParents":info.get("fragmentParents",{}),"eyeGroups":info.get("eyeGroups",{}),
                  "import":imported,"material":material}
        if "mouthGroup" in info:
            output["mouthGroup"] = info["mouthGroup"]
        if "jawContact" in info:
            output["jawContact"] = info["jawContact"]
        if "noseGroup" in info:
            output["noseGroup"] = info["noseGroup"]
        if "earOcclusion" in info:
            output["earOcclusion"] = info["earOcclusion"]
            output["hiddenEars"] = info["hiddenEars"]
        (stage/"assembly.json").write_text(json.dumps(output,indent=2),encoding="utf-8")
        stage.rename(destination)
    return destination/"assembly.json"
