"""Infer a concealed lash footprint from the same drawing's registered eye layers."""
import numpy as np
from PIL import Image
from scipy import ndimage


def _pigment(tile):
    a = np.asarray(tile.getchannel("A"))
    y,x = np.nonzero(a >= 128)
    return np.column_stack((x,y))


def _joins_visible_parts(region, visible_parts, donor_band, reach):
    support = ndimage.binary_dilation(region,structure=np.ones((3,3),bool),iterations=reach,mask=donor_band)
    anchored = support & (visible_parts>0)
    if not anchored.any():
        return False
    center = np.median(np.nonzero(region)[1])
    # A true break connects two distinct visible pieces. A ragged fringe
    # beside the same already connected stroke must stay as drawn.
    anchors = []
    for label in np.unique(visible_parts[anchored]):
        samples = np.nonzero(anchored & (visible_parts==label))[1]
        if samples.size>=max(2,reach):
            anchors.append(np.median(samples))
    return bool(anchors and min(anchors)<center<max(anchors))


def propose(target, donor, hair, drawn):
    target_iris = _pigment(target.tiles["iris"])
    donor_iris = _pigment(donor.tiles["iris"])
    if min(len(target_iris),len(donor_iris)) < 32:
        return None
    src, dst = np.median(donor_iris,axis=0), np.median(target_iris,axis=0)
    across = dst + target.origin - src - donor.origin
    distance = np.linalg.norm(across)
    if distance < 1:
        return None
    direction = across / distance
    scale_to = np.ptp(np.percentile(target_iris @ direction,[2,98]))+1
    scale_from = np.ptp(np.percentile(donor_iris @ direction,[2,98]))+1
    scale = scale_to/scale_from
    if scale_to < 5 or not .72 <= scale <= 1.4 or distance < 1.6*scale_to:
        return None
    mirror = np.eye(2)-2*np.outer(direction,direction)
    # Include the potential concealed outer tip, even outside the current lid's tile.
    padding = int(np.ceil(scale_to*.65))
    origin = np.maximum(0,np.array(target.origin)-padding)
    end = np.minimum(hair.size,np.array(target.origin)+target.size+padding)
    crop = (*origin,*end)
    h,w = (end-origin)[::-1]
    yy,xx = np.mgrid[:h,:w]
    local = np.stack((xx,yy),axis=2) + origin-target.origin
    to_donor = (local-dst) @ mirror/scale + src
    cover = np.asarray(hair.crop(crop))==255
    if not cover.any():
        return None
    tx,ty = target.origin-origin
    height,width = target.size[::-1]
    rest = np.zeros((h,w),bool)
    rest[ty:ty+height,tx:tx+width] = np.asarray(target.tiles["upperLid"].getchannel("A"))>0
    donor_ink = np.asarray(donor.tiles["upperLid"].getchannel("A"),dtype=float)
    projected = ndimage.map_coordinates(donor_ink,to_donor[...,::-1].transpose(2,0,1),order=1,mode="constant")
    # Fit the seam to the visible upper stroke away from the hair edge. Reject poor pairs.
    bare = ndimage.distance_transform_edt(~cover)>max(1,.08*scale_to)
    shared = (rest & bare).any(0) & (projected>=128).any(0)
    columns = np.flatnonzero(shared)
    if len(columns)<max(5,.35*scale_to):
        return None
    residuals = [np.median(np.where(rest[:,x]&bare[:,x])[0])-np.median(np.where(projected[:,x]>=128)[0]) for x in columns]
    offset = np.median(residuals)
    mad = np.median(np.abs(residuals-offset))
    if abs(offset)>.25*scale_to or mad>max(1,.10*scale_to):
        return None
    projected = ndimage.shift(projected,(offset,0),order=1,mode="constant")
    band = projected>=96
    x_rest = xx[rest]
    if not len(x_rest) or not np.any(band&cover):
        return None
    # A missing end must extend beyond the observed stroke and meet it at the same occluder.
    labels,count = ndimage.label(band & cover & ~rest,structure=np.ones((3,3)))
    nearest = ndimage.distance_transform_edt(~rest)
    widths = rest[:,columns].sum(0)
    stroke_width = float(np.median(widths))
    visible_parts,num_parts = ndimage.label(rest,structure=np.ones((3,3),bool))
    anchor_reach = max(2, int(round(min(.15*scale_to,stroke_width/2))))
    eligible = np.zeros_like(rest)
    bridges = np.zeros_like(rest)
    for label in range(1,count+1):
        region = labels==label
        x = xx[region]
        reach = max(x_rest.min()-x.min(),x.max()-x_rest.max())
        if reach>=max(2,.5*stroke_width) and nearest[region].min()<=max(2,.15*scale_to):
            eligible |= region
        elif (num_parts>1 and x_rest.min()<x.min() and x.max()<x_rest.max()
              and 2<=np.ptp(x)<=scale_to
              and _joins_visible_parts(region,visible_parts,band,anchor_reach)):
            eligible |= region
            bridges |= region
    if not eligible.any():
        return None
    # Retain material with a possible line of sight as the upper lid descends.
    travel = max(1,round(np.ptp(target_iris[:,1])))
    reveal = ~cover
    for step in range(1,min(travel+1,h)):
        reveal[:-step] |= ~cover[step:]
    hidden = eligible & reveal
    if hidden.sum()<3:
        return None
    # Guide the texture with this eye's own pigment at the seam.
    # The nearest dark pixel at a crossing can belong to the iris. Sample
    # the exposed, registered lash where both independent outlines agree.
    reliable = rest & bare & (ndimage.distance_transform_edt(~band)<=max(1,.06*scale_to))
    if reliable.sum() < max(5,.35*scale_to):
        return None
    colors = np.asarray(drawn.crop(crop).convert("RGB"))
    # Reflect the corresponding pigment along the other eye's stroke. Transfer
    # the median color difference on the exposed common section of this drawing.
    # This avoids extending one iris-colored sample across the entire hidden tip.
    mapped = (local-np.array([0,offset])-dst) @ mirror/scale + src
    uv = mapped[...,::-1].transpose(2,0,1)
    donor_color = np.asarray(donor.tiles["upperLid"].convert("RGB"),float)
    projected_color = np.stack([ndimage.map_coordinates(donor_color[:,:,c]*donor_ink,uv,order=1,mode="constant")
                                for c in range(3)],axis=2)/np.maximum(projected[:,:,None],1)
    common = reliable & (projected>=128)
    if not common.any():
        return None
    correction = np.median(colors[common].astype(float)-projected_color[common],axis=0)
    rgb = np.rint(projected_color+correction).clip(0,255).astype(np.uint8)
    # A strand can still transmit ink where it covers the entire vertical
    # travel. Require measured color mixing on that same connected stroke and
    # a real, nearby portion that can emerge from behind the strand.
    if np.any(eligible & ~reveal):
        from services.inpainting.hair_glaze import split_lash_crossing
        probe = Image.fromarray(np.dstack((rgb,eligible.astype(np.uint8)*255)))
        paint = Image.fromarray(np.dstack((colors,cover.astype(np.uint8)*255)))
        split = split_lash_crossing(paint,probe,probe,np.ones_like(cover))
        if split is not None:
            samples = np.asarray(split[0].getchannel("A"))>0
            for label in np.unique(labels[eligible & ~reveal]):
                region = (labels==label) & eligible
                supported = samples & region & reveal
                if supported.any(0).sum()>=max(3,stroke_width):
                    near = ndimage.distance_transform_edt(~supported)<=travel
                    hidden |= region & near
    guide = np.zeros((h,w,4),np.uint8)
    guide[hidden,:3] = rgb[hidden]
    guide[hidden,3] = 255
    return {"origin":tuple(map(int,origin)), "hidden":Image.fromarray(hidden),"guide":Image.fromarray(guide),
            "scale":float(scale), "verticalOffset":float(offset), "fitColumns":int(len(columns)),
            "medianAbsoluteResidual":float(mad),"pixels":int(hidden.sum()),"bridge":bool((hidden&bridges).any())}
