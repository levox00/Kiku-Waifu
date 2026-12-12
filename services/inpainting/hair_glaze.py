"""Reconstruct local hair transmission over a registered, concealed upper lash."""
import numpy as np
from PIL import Image
from scipy import ndimage


def _hair_sample(rgb, covered, known, y, x, reach, step):
    samples = []
    for distance in range(1,reach+1):
        row = y+distance*step
        if row<0 or row>=covered.shape[0] or not covered[row,x]:
            break
        if known[row,x]:
            samples.append((distance,rgb[row,x]))
            if len(samples)==3:
                break
    if samples:
        return samples[0][0],np.median([color for _,color in samples],axis=0)


def split_lash_crossing(hair, lash, between, visible):
    """Return backing and glaze in the caller's crop, or None without a supported color mixture."""
    paint = np.asarray(hair,dtype=float)
    ink = np.asarray(lash,dtype=float)
    opaque = (paint[:,:,3]==255) & np.asarray(visible,dtype=bool)
    footprint = (ink[:,:,3]>0) & opaque
    bare = opaque & ~ndimage.binary_dilation(ink[:,:,3]>0,iterations=1)
    widths = footprint.sum(axis=0)
    backing = np.zeros_like(paint,dtype=np.uint8)
    transmission = np.zeros(footprint.shape,dtype=np.uint8)
    for y,x in zip(*np.nonzero(footprint)):
        reach = 2*widths[x]+4
        pair = [_hair_sample(paint[:,:,:3],opaque,bare,y,x,reach,step) for step in (1,-1)]
        neighbors = [sample for sample in pair if sample is not None]
        if not neighbors:
            continue
        base = sum(color/dist for dist,color in neighbors) / sum(1/dist for dist,_ in neighbors)
        direction = ink[y,x,:3]-base
        if np.max(abs(direction))<16:
            continue
        difference = paint[y,x,:3]-base
        fraction = float(np.dot(difference,direction)/np.dot(direction,direction))
        if not 0<fraction<1 or np.max(abs(difference-fraction*direction))>8:
            continue
        transmission[y,x] = round(255*fraction)
        backing[y,x] = [*np.rint(base),255]
    if (transmission>0).sum()<3 or (transmission>0).any(0).sum()<2:
        return None
    # Solve source-over at 8-bit precision, including intervening editable layers.
    # A saturated channel can limit the representable transmission at that pixel.
    bottom = Image.fromarray(backing)
    under = np.asarray(Image.alpha_composite(bottom,between).convert("RGB"),dtype=float)
    clear = transmission.astype(int)
    source = paint[:,:,:3]
    while True:
        alpha = (255-clear)[:,:,None]
        color = np.rint((255*source-clear[:,:,None]*under)/np.maximum(1,alpha)).clip(0,255)
        composed = np.floor((color*alpha+under*clear[:,:,None]+127)/255)
        invalid = (clear>0) & np.any(composed!=source,axis=2)
        if not invalid.any():
            break
        clear[invalid] -= 1
    selected = clear>0
    if selected.sum()<3 or selected.any(0).sum()<2:
        return None
    backing[~selected] = 0
    glaze = np.asarray(hair).copy()
    glaze[selected,:3] = color[selected]
    glaze[selected,3] = 255-clear[selected]
    return Image.fromarray(backing),Image.fromarray(glaze)


def _registered_tile(layer, area):
    _,_,bounds,image = layer
    x,y = bounds["x"],bounds["y"]
    return image.crop((area[0]-x,area[1]-y,area[2]-x,area[3]-y))


def _stroke_sweep(ordered, ident, eye_group, size, area):
    """Use the same registered lid trajectory as the editable keyform generator."""
    from services.generation.eye_closure import registered_eye
    parts = dict(eye_group["parts"])
    role = "upperLidExtension/"+ident
    parts[role] = ident
    layers = {}
    for key,_,bounds,tile in ordered:
        if key in parts.values():
            x,y = bounds["x"],bounds["y"]
            layers[key] = (x,y,x+tile.width,y+tile.height),tile
    eye = registered_eye(layers,parts,size,eye_group["basis"],(role,),project_lash=True)
    relative = (area[0]-eye.origin[0],area[1]-eye.origin[1],area[2]-eye.origin[0],area[3]-eye.origin[1])
    envelope = np.zeros((area[3]-area[1],area[2]-area[0]),bool)
    samples = max(2,1+int(np.ceil(np.max(eye.bottom-eye.top))))
    for amount in np.linspace(0,1,samples):
        # Use the broader stroke for the backing envelope, so the support
        # also covers sampling and keyform interpolation near the edges.
        tile = eye.pose(amount,project_width=False)[role]
        envelope |= np.asarray(tile.getchannel("A").crop(relative))>=8
    return envelope


def _continue_transmission(base,glaze,hair,middle,envelope,visible):
    """Carry measured transmission only along connected hair crossed by the moving stroke."""
    base_rgba = np.array(base)
    glaze_rgba = np.array(glaze)
    original = np.asarray(hair)
    measured = base_rgba[:,:,3]>0
    open_paint = (original[:,:,3]==255) & visible
    domain = (envelope | measured) & open_paint
    regions,count = ndimage.label(domain,structure=np.ones((3,3),bool))
    for i in range(1,count+1):
        region = regions==i
        seeds = region & measured
        if seeds.any(0).sum()<3:
            continue
        # A layer already present below the foreground requires its own mixture
        # estimate. Extrapolate only into empty space at the neutral pose.
        eligible = region & ~measured & (np.asarray(middle.getchannel("A"))==0)
        if not eligible.any():
            continue
        # Distinguish adjoining strands by their paint as well as connectivity.
        sample_colors = base_rgba[seeds,:3].astype(float)
        tone = np.median(sample_colors,axis=0)
        spread = np.maximum(8,np.percentile(np.abs(sample_colors-tone),90,axis=0))
        eligible &= (np.abs(original[:,:,:3].astype(float)-tone)<=2*spread).all(2)
        distance, nearest = ndimage.distance_transform_edt(~seeds,return_indices=True)
        clear = 255-glaze_rgba[:,:,3]
        local = clear[tuple(nearest)]
        widths = seeds.sum(axis=0)
        radius = np.median(widths[widths>0])
        # Use the nearby measured strength at the seam. Beyond one stroke
        # width fall back to the typical value for this connected paint.
        blend = np.minimum(distance/radius,1)**2
        strength = np.rint((1-blend)*local+blend*np.median(clear[seeds])).astype(np.uint8)
        base_rgba[eligible] = original[eligible]
        glaze_rgba[eligible,3] = 255-strength[eligible]
    return Image.fromarray(base_rgba),Image.fromarray(glaze_rgba)


def _solid_paint(image):
    pixels = np.asarray(image)
    colors, counts = np.unique(pixels[pixels[:,:,3]==255,:3], axis=0, return_counts=True)
    if not len(colors):
        return None, 0
    index = counts.argmax()
    return colors[index], counts[index]/counts.sum()


def _misplaced_skin(face, hair_owner, hair, original, between, envelope, visible):
    """Find flat face-colored paint occluding a lash in a mislabeled hair tile."""
    skin, prevalence = _solid_paint(face)
    hair_color, _ = _solid_paint(hair_owner)
    if prevalence < .1 or hair_color is None or np.max(abs(skin.astype(int)-hair_color)) < 32:
        return None
    hair_pixels = np.asarray(hair_owner)
    opaque = hair_pixels[:,:,3]==255
    if ((hair_pixels[opaque,:3]==skin).all(1)).mean() >= .06:
        return None
    source = np.asarray(original)
    same = (source[:,:,:3]==skin).all(2) & (source[:,:,3]==255)
    cover = np.asarray(hair)[:,:,3]==255
    movable = same & cover & envelope & visible & (np.asarray(between)[:,:,3]==0)
    # Require the flat patch to continue into exposed paint beyond the owner.
    reachable = ndimage.binary_propagation(same & ~cover, mask=same)
    selected = movable & reachable
    return Image.fromarray(selected) if selected.any() else None


def apply_lash_glazes(ordered, requests, source, editable, eye_groups=None):
    """Split only the visible hair owner above each requested stroke. Return its backing bindings."""
    bindings = []
    for ident,covers in requests:
        for cover in covers:
            ids = [row[0] for row in ordered]
            start,end = ids.index(ident),ids.index(cover)
            _,_,bounds,ink = ordered[start]
            x,y = bounds["x"],bounds["y"]
            eye_group = (eye_groups or {}).get(ident)
            pad = ink.height*2+5
            if eye_group:
                pad = max(pad,max(row[3].height for row in ordered if row[0] in eye_group["parts"].values()))
            area = (max(0,x-pad),max(0,y-pad),min(source.width,x+ink.width+pad),min(source.height,y+ink.height+pad))
            lash = _registered_tile(ordered[start],area)
            hair = _registered_tile(ordered[end],area)
            visible = np.ones(lash.size[::-1],dtype=bool)
            for above in ordered[end+1:]:
                visible &= np.asarray(_registered_tile(above,area).getchannel("A"))==0
            middle = Image.new("RGBA",lash.size)
            for layer in ordered[start:end]:
                middle.alpha_composite(_registered_tile(layer,area))
            result = split_lash_crossing(hair,lash,middle,visible)
            if result is None:
                continue
            base,glaze = result
            observed = int(np.count_nonzero(base.getchannel("A")))
            skin = None
            if eye_group and eye_group.get("basis")=="registered-aperture-and-visible-lash":
                envelope = _stroke_sweep(ordered,ident,eye_group,source.size,area)
                base,glaze = _continue_transmission(base,glaze,hair,middle,envelope,visible)
                face_id = eye_group["skinReceiver"]
                face = ordered[ids.index(face_id)][3]
                skin = _misplaced_skin(face,ordered[end][3],hair,source.crop(area),middle,envelope,visible)
            changed = base.getchannel("A")
            key,name,position,tile = ordered[end]
            edited = tile.copy()
            offset = area[0]-position["x"],area[1]-position["y"]
            edited.paste(glaze,offset,changed)
            ordered[end] = key,name,position,edited
            top_source = editable.get(key,source).copy()
            top_source.paste(glaze,area[:2],changed)
            editable[key] = top_source
            if skin is not None:
                # The exact source pixels become an opaque backing under the lash.
                # Moving the hair owner no longer moves those pixels with it.
                edited.paste((0,0,0,0),offset,skin)
                backing = Image.composite(source.crop(area),Image.new("RGBA",hair.size),skin)
                rect = backing.getbbox()
                skin_pos = {"x":area[0]+rect[0],"y":area[1]+rect[1],"width":rect[2]-rect[0],"height":rect[3]-rect[1]}
                skin_key = ident+"-skin-"+cover
                ordered.insert(start,(skin_key,"face - under "+name+" by lash",skin_pos,backing.crop(rect)))
                bindings.append({"id":skin_key,"movesWith":face_id,"coverLayers":[ident],
                                 "kind":"skin-beneath-lash","sourcePixels":int(np.count_nonzero(skin))})
                start += 1
            base_key = ident+"-base-"+cover
            rect = base.getbbox()
            new_pos = {"x":area[0]+rect[0],"y":area[1]+rect[1],"width":rect[2]-rect[0],"height":rect[3]-rect[1]}
            base_name = name+" - beneath lash"
            if any(row[1]==base_name for row in ordered):
                base_name += " ("+ident+")"
            ordered.insert(start,(base_key,base_name,new_pos,base.crop(rect)))
            base_source = source.copy()
            base_source.paste(base,area[:2],changed)
            editable[base_key] = base_source
            bindings.append({"id":base_key,"movesWith":cover,"coverLayers":[ident],
                             "kind":"hair-beneath-lash","observedPixels":observed})
            if eye_group:
                bindings[-1]["sweptPixels"] = int(np.count_nonzero(changed))-observed
    return bindings
