"""Cut visible pixels from the unresized source for a layered Cubism PSD."""
import json
from hashlib import sha256

import numpy as np
from PIL import Image

from packages.runtime.registration import REGISTERED_WORK, raster_registration
from services.generation.cubism_artwork import write_layers


def recover_uniform_exterior(matches, owners):
    """Recover clear exterior pixels when the segmenter labels most flat padding as material."""
    content = ~matches
    rows = np.flatnonzero(content.any(axis=1))
    cols = np.flatnonzero(content.any(axis=0))
    if not len(rows):
        return
    top, bottom = rows[0], rows[-1] + 1
    left, right = cols[0], cols[-1] + 1
    height, width = owners.shape
    if min(top, height-bottom, left, width-right) < 2:
        return
    strips = (owners[:top], owners[bottom:], owners[top:bottom,:left], owners[top:bottom,right:])
    assigned = sum(np.count_nonzero(strip > 0) for strip in strips)
    if assigned <= sum(strip.size for strip in strips) / 2:
        return
    # A pixel needs an unobstructed horizontal AND vertical path to the border.
    # This preserves enclosed details as well as a U-shaped recess blocked on one axis.
    x = np.arange(width)
    y = np.arange(height)[:,None]
    row_left = content.argmax(axis=1)[:,None]
    row_right = width - 1 - content[:,::-1].argmax(axis=1)[:,None]
    col_top = content.argmax(axis=0)
    col_bottom = height - 1 - content[::-1].argmax(axis=0)
    horizontal = (x < row_left) | (x > row_right) | ~content.any(axis=1)[:,None]
    vertical = (y < col_top) | (y > col_bottom) | ~content.any(axis=0)
    owners[horizontal & vertical] = -2


def mark_backdrop(source, owners, through, transform):
    """Split only connected empty-canvas evidence in an opaque flat-background drawing."""
    if source.getchannel("A").getextrema() != (255,255):
        return
    rgb = np.asarray(source)[:,:,:3]
    border = np.concatenate((rgb[0], rgb[-1], rgb[1:-1,0], rgb[1:-1,-1]))
    colors, counts = np.unique(border,axis=0,return_counts=True)
    chosen = int(counts.argmax())
    if counts[chosen] < .95 * len(border):
        return
    free = Image.fromarray(through).transform(
        source.size, Image.Transform.AFFINE, transform, Image.Resampling.BILINEAR)
    matches = np.all(rgb == colors[chosen],axis=2)
    eligible = (owners == 0) & matches & (np.asarray(free) >= .95)
    border_seed = eligible.copy()
    border_seed[1:-1,1:-1] = False
    from scipy.ndimage import binary_propagation
    owners[binary_propagation(border_seed,mask=eligible)] = -2
    recover_uniform_exterior(matches, owners)


def visible_owners(source, provider_size, material, source_to_provider, *, separate_backdrop=False):
    """Compare visible opacity contributions, accounting for the ordered front layers."""
    shape = (source.height, source.width)
    best = np.zeros(shape, np.uint8)
    runner_up = np.zeros_like(best)
    owners = np.zeros(shape, np.int32)
    through = np.ones(provider_size[::-1], np.float32)
    transform = tuple(np.asarray(source_to_provider)[:2].ravel())
    for index in reversed(range(len(material))):
        _, _, bounds, rgba = material[index]
        x, y = bounds["x"], bounds["y"]
        width, height = rgba.size
        if x < 0 or y < 0 or x + width > provider_size[0] or y + height > provider_size[1]:
            raise ValueError("Material lies outside the registered provider canvas")
        window = np.s_[y:y+height, x:x+width]
        alpha = np.asarray(rgba.getchannel("A"))
        contribution = np.zeros(provider_size[::-1], np.uint8)
        contribution[window] = np.rint(through[window] * alpha).astype(np.uint8)
        through[window] *= 1.0 - alpha.astype(np.float32) / 255.0
        sampled = Image.fromarray(contribution).transform(
            source.size, Image.Transform.AFFINE, transform, Image.Resampling.BILINEAR)
        votes = np.asarray(sampled)
        wins = votes > best
        runner_up = np.maximum(runner_up, np.minimum(best, votes))
        best = np.maximum(best, votes)
        owners[wins] = index + 1
    # Require at least 60% visible opacity and a 25 percentage-point lead.
    owners[(best < 153) | (best.astype(np.int16) - runner_up < 64)] = 0
    owners[np.asarray(source.getchannel("A")) == 0] = -1
    if separate_backdrop:
        mark_backdrop(source,owners,through,transform)
    return owners


def source_cutouts(source, owners, material, counts):
    pixels = np.asarray(source)
    identifiers = [(item[0], item[1]) for item in material]
    roles = [(-2, ("inferred-backdrop", "Vermuteter Hintergrund")),
             *enumerate([("unresolved", "Ungeklaerte Zuordnung"), *identifiers])]
    for label, (ident, name) in roles:
        mask = Image.fromarray(owners == label)
        box = mask.getbbox()
        if box is None:
            continue
        left, top, right, bottom = box
        keep = np.asarray(mask.crop(box))
        rgba = pixels[top:bottom, left:right].copy()
        rgba[~keep] = 0
        counts[ident] = int(keep.sum())
        bounds = {"x": left, "y": top, "width": right-left, "height": bottom-top}
        yield ident, name, bounds, Image.fromarray(rgba)


def recover_hair_rim(source, owners, hair, source_to_provider):
    """Bind unresolved silhouette pixels to a nearby hair cut with matching outline ink."""
    from scipy import ndimage

    if not hair or not np.any(owners == 0):
        return set()
    pixels = np.asarray(source)
    opaque = pixels[:, :, 3] > 0
    if opaque.all() or not np.any(owners > 0):
        return set()
    # One provider texel bounds the registration uncertainty on the original canvas.
    # Very coarse inputs offer insufficient edge evidence at their native footprint.
    scale = np.linalg.svd(np.asarray(source_to_provider)[:2, :2], compute_uv=False).min()
    if not np.isfinite(scale) or scale <= 0 or 1 / scale > 8:
        return set()
    radius = max(1, int(np.ceil(1 / scale)))
    exterior = np.zeros(opaque.shape, bool)
    exterior[[0, -1], :] = ~opaque[[0, -1], :]
    exterior[:, [0, -1]] = ~opaque[:, [0, -1]]
    exterior = ndimage.binary_propagation(exterior, mask=~opaque)
    search = (owners == 0) & opaque & ndimage.binary_dilation(exterior, iterations=radius)
    if not search.any():
        return set()
    # Require a single material in the neighborhood. Two touching objects can
    # share the same ink. A transparent interval can separate two similar tips.
    known = owners > 0
    # Allow one texel of uncertainty on each of two competing fragment edges.
    size = 4 * radius + 1
    largest = ndimage.maximum_filter(np.where(known, owners, 0), size=size)
    smallest = ndimage.minimum_filter(np.where(known, owners, np.iinfo(owners.dtype).max), size=size)
    y, x = np.where(search & (largest == smallest) & np.isin(largest, hair))
    if not y.size:
        return set()
    distance, nearest = ndimage.distance_transform_edt(~known, return_indices=True)
    sy, sx = nearest[:, y, x]
    colors = pixels[y, x, :3].astype(np.int16) - pixels[sy, sx, :3]
    accept = (distance[y, x] <= radius) & (np.abs(colors).max(axis=1) <= 2)
    for step in range(1, radius):
        iy = np.rint(y + (sy - y) * (step / radius)).astype(np.intp)
        ix = np.rint(x + (sx - x) * (step / radius)).astype(np.intp)
        accept &= opaque[iy, ix]
    owners[y[accept], x[accept]] = largest[y[accept], x[accept]]
    return set(largest[y[accept], x[accept]])


def bind_fragment_edges(source, cutouts, parents, hair_ids, transform):
    """Resolve edges after splitting so two strands of the same material can compete."""
    if not hair_ids or not any(key == "unresolved" for key, *_ in cutouts):
        return cutouts
    pixels = np.asarray(source)
    if pixels[:, :, 3].min() == 255:
        return cutouts
    owners = np.where(pixels[:, :, 3] > 0, 0, -1).astype(np.int32)
    hair = []
    for label, (key, _, box, tile) in enumerate(cutouts, 1):
        if key == "unresolved":
            continue
        fragment = parents.get(key, {})
        if fragment.get("sourceLayerId", key) in hair_ids and fragment.get("selection") != "residual":
            hair.append(label)
        x, y = box["x"], box["y"]
        owners[y:y+tile.height, x:x+tile.width][np.asarray(tile.getchannel("A")) > 0] = label
    changed = recover_hair_rim(source, owners, hair, transform)
    if not changed:
        return cutouts
    result = []
    for label, row in enumerate(cutouts, 1):
        key, name, _, _ = row
        if key != "unresolved" and label not in changed:
            result.append(row)
            continue
        keep = Image.fromarray(owners == (0 if key == "unresolved" else label))
        box = keep.getbbox()
        if box:
            x, y, r, b = box
            rgba = pixels[y:b, x:r].copy()
            rgba[~np.asarray(keep.crop(box))] = 0
            result.append((key, name, {"x": x, "y": y, "width": r-x, "height": b-y}, Image.fromarray(rgba)))
    return result


def write_source_artwork(project, provider_size, material, destination, *, material_path=None, import_path=None,
                         ear_occlusion=()):
    directory = project / "decomposition"
    request = json.loads((directory / "request.json").read_bytes())
    source_path = project / "source.png"
    if sha256(source_path.read_bytes()).hexdigest() != request["inputSha256"]:
        raise ValueError("Source image differs from the decomposition input")
    with Image.open(source_path) as raw:
        orientation = raw.getexif().get(274, 1)
        source = raw.convert("RGBA")
    with Image.open(directory / "work.png") as work:
        registered_hash = sha256((project / REGISTERED_WORK).read_bytes()).hexdigest()
        mapping = raster_registration(source.size, work.size, provider_size, orientation, request, registered_hash)
    transform = np.matmul(mapping["workToRig"], mapping["sourceToWork"])
    owners = visible_owners(source, provider_size, material, transform, separate_backdrop=True)
    counts = {}
    info = write_layers(source.size, source_cutouts(source, owners, material, counts), destination)
    if import_path is not None:
        from services.generation.eye_material import refine_eyes
        from services.generation.ear_depth import keep_hidden_ears
        from services.generation.mouth_material import refine_mouth
        from services.generation.nose_material import add_backing, refine_source_nose
        from services.generation.hair_fragments import split_visible_hair
        from services.generation.jaw_contact import refine_jaw_contact
        if material_path is None:
            raise ValueError("An authoring import needs a matching editable material file")
        parents = {}
        revised,entries,order,eyes = refine_eyes(source,owners,material)
        mouth = refine_mouth(source,revised,entries,order)
        jaw = refine_jaw_contact(source,revised,entries)
        nose = refine_source_nose(source, revised, entries, order, transform)
        ranks = {ident:i for i,ident in enumerate(["inferred-backdrop","unresolved",*order])}
        sorted_cuts = sorted(source_cutouts(source,revised,entries,{}),key=lambda row:ranks[row[0]])
        cutouts = list(split_visible_hair(sorted_cuts, parents, source=source))
        hair_ids = {row[0] for row in material if row[1].casefold() in {"front hair", "back hair", "hair"}}
        cutouts = bind_fragment_edges(source, cutouts, parents, hair_ids, transform)
        visible_counts = {ident: int(np.count_nonzero(rgba.getchannel("A")))
                          for ident, _, _, rgba in cutouts}
        overrides = add_backing(cutouts, nose, source.size) if nose else {}
        hidden = keep_hidden_ears(cutouts, material, ear_occlusion, source.size, transform, overrides)
        imported = write_layers(source.size, cutouts, import_path)
        imported.update({"sourceSha256":request["inputSha256"],"fragmentParents":parents,"eyeGroups":eyes,
                         "visiblePixelsPerLayer":visible_counts,
                         "withoutAssignedPixels":[row[0] for row in material if row[0] not in counts]})
        info["authoringImport"] = imported
        if mouth:
            imported["mouthGroup"] = mouth
        if jaw:
            imported["jawContact"] = jaw
        if nose:
            imported["noseGroup"] = nose
        if ear_occlusion:
            imported["earOcclusion"] = ear_occlusion
            imported["hiddenEars"] = hidden
        info["editableMaterial"] = write_layers(source.size, cutouts, material_path, editable_source=source,
                                                source_overrides=overrides)
    elif material_path is not None:
        info["editableMaterial"] = write_layers(source.size, source_cutouts(source, owners, material, counts),
                                                material_path, editable_source=source)
    return {
        **info, "coordinateSpace": "original-source-pixel-edges", "sourceToProvider": transform.tolist(),
        "sourceSha256": request["inputSha256"], "pixelOrigin": "visible-source-only",
        "ownership": "estimated-from-visible-opacity", "visiblePixelsPerLayer": counts,
        "withoutAssignedPixels": [ident for ident, _, _, _ in material if ident not in counts],
    }
