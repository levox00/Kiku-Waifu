"""Prepare layered PSD artwork for authoring in the Cubism Editor, directly from one image."""
import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from packages.runtime.render import read_layer
from packages.schemas import validate
from services.generation import creator
from services.generation.ear_depth import material_order
from services.generation.lash_coverage import apply_coverage
from services.generation.see_through import SeeThrough


def load_material(directory):
    handoff = json.loads((directory / "layers.json").read_bytes())
    graph = validate(handoff["graph"], expected_kind="CharacterGraph")
    size = (graph["canvas"]["width"], graph["canvas"]["height"])
    material = []
    coverage = {c["preparedLayerId"]: c for c in handoff.get("lashCoverage", ())}
    if len(coverage) != len(handoff.get("lashCoverage", ())):
        raise ValueError("Duplicate lash coverage")
    for raw in handoff["layers"]:
        layer = validate(raw, expected_kind="LayerAsset")
        assets = {}
        for field in ("rgba", "mask"):
            if field in layer:
                ident = layer[field]["assetId"]
                asset = (directory / (ident+".png")).resolve(strict=True)
                if asset.parent != directory.resolve():
                    raise ValueError("Artwork asset outside the prepared layers")
                assets[ident] = asset.read_bytes()
        rgba = read_layer(layer, assets)
        name = handoff["tags"][layer["id"]]
        if layer["id"] in coverage:
            record = coverage.pop(layer["id"])
            if name != record["tag"] or name not in ("eyelash-l", "eyelash-r") or "mask" in layer:
                raise ValueError("Unexpected lash material")
            rgba = apply_coverage(rgba, layer["bounds"], record)
        material.append((layer["id"], name, layer["bounds"], rgba))
    if coverage:
        raise ValueError("Missing lash material")
    return size, material_order(material, handoff.get("earOcclusion", ()))


def write_layers(size, material, path, *, editable_source=None, source_overrides=None, folder_paths=None):
    from psd_tools import PSDImage
    from psd_tools.api.layers import Group, PixelLayer
    from psd_tools.constants import BlendMode
    from services.generation.psd_parts import pixel_layers

    composite = Image.new("RGBA", size)
    document = PSDImage.frompil(composite)
    folders = {():document}
    layers = []
    for ident, name, bounds, rgba in material:
        x, y = bounds["x"], bounds["y"]
        composite.alpha_composite(rgba, (x,y))
        source = (source_overrides or {}).get(ident, editable_source)
        if source is not None and (editable_source is None or source.size!=size):
            raise ValueError("An editable layer source must be registered to the material canvas")
        original_tile = rgba if source is None else source.crop((x,y,x+rgba.width,y+rgba.height))
        folder_path = tuple(folder_paths[ident]) if folder_paths is not None else ()
        for i in range(1,len(folder_path)+1):
            prefix = folder_path[:i]
            if prefix not in folders:
                group = Group.new(folders[prefix[:-1]],name=prefix[-1])
                group.blend_mode = BlendMode.PASS_THROUGH
                # PSD readers consult either the layer record or the section
                # divider. Write the same blending instruction in both fields.
                group._record.blend_mode = BlendMode.PASS_THROUGH
                folders[prefix] = group
        psd_layer = PixelLayer.frompil(original_tile, folders[folder_path], name=name, left=x, top=y)
        if psd_layer.has_mask():
            psd_layer.remove_mask()
        layer_info = {"name":name, "id":ident, "bounds":bounds, "rgbaSha256":sha256(rgba.tobytes()).hexdigest()}
        if folder_path:
            layer_info["folderPath"] = list(folder_path)
        if editable_source is not None:
            # Source opacity already carries antialias coverage. The editable mask selects
            # ownership only, so partially transparent original strokes are not attenuated twice.
            selection = rgba.getchannel("A").point(lambda a: 255 if a else 0)
            psd_layer.create_mask(selection)
            layer_info["maskSha256"] = sha256(selection.tobytes()).hexdigest()
            layer_info["sourceTileSha256"] = sha256(original_tile.tobytes()).hexdigest()
        layers.append(layer_info)
    if not layers:
        raise ValueError("No artwork layers")
    # The merged PSD preview uses white-matted colour and a separate alpha channel.
    alpha = composite.getchannel("A")
    matted = Image.new("RGB", size, "white")
    matted.paste(composite.convert("RGB"),mask=alpha)
    record = document._record
    layer_info = record.layer_and_mask_information.layer_info
    layer_info.layer_count = -len(layer_info.layer_records)
    record.image_data.set_data([band.tobytes() for band in (*matted.split(),alpha)], record.header)
    with path.open("xb") as stream:
        record.write(stream)
    reopened = PSDImage.open(path)
    if reopened.size != size:
        raise ValueError("Layered PSD failed its reopen check")
    for (folder,actual), expected in zip(pixel_layers(reopened),layers,strict=True):
        if list(folder)!=expected.get("folderPath",[]):
            raise ValueError(f"PSD folder or stacking order differs for {actual.name}")
        bounds = expected["bounds"]
        rgba = actual.topil().convert("RGBA")
        if editable_source is not None:
            mask = actual.mask
            if mask is None or mask.disabled or mask.bbox != actual.bbox:
                raise ValueError(f"PSD mask registration differs for {actual.name}")
            selection = mask.topil()
            if (sha256(selection.tobytes()).hexdigest() != expected["maskSha256"]
                    or sha256(rgba.tobytes()).hexdigest() != expected["sourceTileSha256"]):
                raise ValueError(f"PSD editable source or selection differs for {actual.name}")
            rgba = Image.composite(rgba, Image.new("RGBA",rgba.size), selection)
        if (actual.name != expected["name"] or (actual.left,actual.top) != (bounds["x"],bounds["y"])
                or rgba.size != (bounds["width"],bounds["height"])
                or sha256(rgba.tobytes()).hexdigest()!=expected["rgbaSha256"]):
            raise ValueError(f"PSD layer round-trip differs for {expected['name']}")
    return {"file":path.name, "sha256":sha256(path.read_bytes()).hexdigest(),"size":list(size),"layers":layers}


def write_artwork(directory, path):
    return write_layers(*load_material(directory), path)


def generate_artwork(png, destination, *, job=None, provider=None, workspace=None, local_int8=False, lash_continuation=False):
    destination = Path(destination).absolute()
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    if lash_continuation and not local_int8:
        raise ValueError("A concealed lash needs the local INT8 material profile")
    job = creator.single_image_job(png) if job is None else validate(job,expected_kind="JobConfig")
    if job["exportTargets"] not in (["native"], ["cubism_authoring"]):
        raise ValueError("Artwork preparation only produces source layers for Cubism authoring")
    # The sealed image-only lab profile also supplies the legacy native target.
    # Record the actual target in the new output, preserving the caller's job.
    job = job | {"exportTargets": ["cubism_authoring"]}
    if job["imageMode"]!="single" or job["input"]["primary"]["sha256"] != sha256(png).hexdigest():
        raise ValueError("Expected the bound single input image")
    if job["capabilities"] or job.get("actions") or job["profile"]!="default":
        raise ValueError("Artwork preparation supports the standard image profile; author requested functions in Cubism")
    if local_int8:
        from services.inpainting.motion_material import LocalFlux, prepare_motion_material
        engine = LocalFlux()
    if provider is None:
        root = creator.RESEARCH
        provider = SeeThrough(python=root/"runtime/see-through/Scripts/python.exe", checkout=root/"upstream/see-through",
                              weights=root/"weights/see-through-nf4", bnb_cuda="130")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".cubism-art-",dir=destination.parent) as temp:
        work = Path(temp)
        output = work/"artwork"
        output.mkdir()
        stages = []
        creator._input(output,stages,png,job)
        default_cache = destination.parent/".apex-work" if local_int8 else work/"cache"
        cache = Path(workspace).resolve() if workspace is not None else default_cache
        if cache.is_relative_to(destination.resolve()):
            raise ValueError("The provider cache must be outside the output directory")
        ear_occlusion = creator._decompose(output,stages,png,job,provider,work/"provider",cache)
        from services.generation.source_artwork import write_source_artwork
        size, material = load_material(output/"decomposition")
        info = write_layers(size, material, output/"APEX-Arbeitsmodell.psd")
        source_layers = write_source_artwork(output, size, material, output/"APEX-Originalebenen.psd",
                                             material_path=output/"APEX-Material.psd",import_path=output/"APEX-Import.psd",
                                             ear_occlusion=ear_occlusion)
        manifest = {"format":"apex.cubism-artwork/v1","sourceSha256":sha256(png).hexdigest(),
                    "stages":stages,"psd":info,"sourceLayers":source_layers,"authoring":"Cubism Editor"}
        creator._write(output/"artwork.json",manifest)
        work_file = "APEX-Arbeitsmodell.psd"
        if local_int8:
            material = prepare_motion_material(output,engine,cache/"part-completions",job["seed"],lash_continuation=lash_continuation)
            manifest["motionMaterial"] = material
            work_file = material["import"]
            creator._write(output/"artwork.json",manifest)
        output.rename(destination)
    return destination/work_file
