"""Recover a visible eye aperture from registered pigment and upper-lash evidence."""
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


def _paint_distance(rgb, pixels):
    samples = np.unique(pixels,axis=0)
    if not len(samples):
        return np.full(rgb.shape[:2], np.inf)
    return cKDTree(samples).query(rgb.reshape(-1,3))[0].reshape(rgb.shape[:2])


def textured_eye(image, owners, tags, iris, white, lash, face, lash_samples):
    rgb = image[:,:,:3].astype(float)
    solid = image[:,:,3] >= 240
    ir, wh = owners==iris, owners==white
    interior = ir | wh
    iy,ix = np.where(ir)
    if len(iy)<40 or wh.sum()<12 or not len(lash_samples):
        return None
    h,w = int(np.ptp(iy))+1, int(np.ptp(ix))+1
    if min(h,w)<6 or max(h,w)>3*min(h,w):
        return None
    aperture = ndimage.binary_closing(interior,structure=np.ones((3,3))) | interior
    cols = np.flatnonzero(aperture.any(axis=0))
    if len(cols)<w or np.max(np.diff(cols),initial=0)>max(2,w//6):
        return None
    yy,xx = np.indices(ir.shape)
    top = np.interp(xx[0], cols, aperture[:,cols].argmax(axis=0))
    bottom = np.interp(xx[0], cols, len(ir)-1-aperture[::-1,cols].argmax(axis=0))
    luma = rgb @ [.2126,.7152,.0722]
    lash_level = lash_samples @ [.2126,.7152,.0722]
    dark = lash_samples[lash_level <= np.quantile(lash_level,.45)]
    if len(dark)<3:
        return None
    pigment = np.median(dark, axis=0)
    ink_distance = np.linalg.norm(rgb-pigment, axis=2)
    # Even dark irises can sit immediately beside dark lashes. Match the tint
    # as well as the brightness to the observed lash on this character.
    ink_chroma = np.linalg.norm((rgb-rgb.mean(axis=2,keepdims=True))-(pigment-pigment.mean()),axis=2)
    skin = np.isin(owners,[face,*tags.get("nose",[])])
    allowed = solid & ((owners==0) | interior | (owners==lash) | skin)
    eye_distance = ndimage.distance_transform_edt(~interior)
    nearby_skin = skin & solid & (eye_distance>max(2,.16*w))
    if nearby_skin.sum()<8 or np.median(luma[nearby_skin])-np.median(dark@[.2126,.7152,.0722])<28:
        return None
    band = (yy>=top-max(3,.24*h)) & (yy<=top+max(2,.17*h)) & (eye_distance<=max(3,.24*h))
    ink = allowed & band & (ink_distance<max(65,np.quantile(np.linalg.norm(dark-pigment,axis=1),.85)+30)) & (ink_chroma<30)
    # Keep one traced arch. Tiny isolated lashes, distant brows and screen-side
    # contours supply no evidence that a complete lid is visible.
    components, n = ndimage.label(ink,structure=np.ones((3,3)))
    if not n:
        return None
    span = []
    for label, box in enumerate(ndimage.find_objects(components),1):
        if box is None:
            continue
        covered = (components==label)
        above = np.count_nonzero(covered & (eye_distance<=2))
        if above >= .30*w and box[1].stop-box[1].start >= .55*w:
            span.append((int(covered.sum()), label))
    if not span:
        return None
    stroke = components==max(span)[1]
    # Follow the anti-aliased rim only one sample beyond its supported paint.
    rim = ndimage.binary_dilation(stroke) & allowed & band & (ink_distance<125) & (ink_chroma<40)
    upper = stroke | rim
    if np.median(luma[wh]) - np.median(luma[upper]) < 40:
        return None
    # The source whites are often blue-gray in shadow. Match actual local
    # whites/iris at each boundary rather than a global skin or white swatch.
    samples = np.zeros(ir.shape,np.uint8)
    samples[ir] = 2
    samples[wh] = 1
    samples[upper] = 0
    good = samples>0
    distance, nearest = ndimage.distance_transform_edt(~good,return_indices=True)
    delta = np.linalg.norm(rgb-rgb[tuple(nearest)],axis=2)
    inside = (yy>=top-1)&(yy<=bottom+1)
    grow = allowed & ~upper & inside & (distance<=max(2,.12*w)) & (delta<34)
    # Between the two source masks a one-pixel uncertainty strip frequently
    # crosses a true paint edge. Seal only gaps bracketed by the visible eye.
    grow |= allowed & ~upper & aperture & (distance<=1.5)
    kinds = np.zeros_like(samples)
    inside_mask = good | grow
    kinds[inside_mask] = samples[tuple(nearest)][inside_mask]
    kinds[upper] = 6
    # Compare uncertain edge pixels with the actual gradients in the iris,
    # sclera, surrounding skin and foreground strand. A coarse hair cut can
    # contain an exposed sliver of iris next to the real strand.
    strand = np.isin(owners,tags.get("front hair",[]))
    vicinity = (xx>=cols[0]-max(2,.25*w)) & (xx<=cols[-1]+max(2,.25*w))
    vicinity &= (yy>=np.min(iy)-.1*h) & (yy<=np.max(iy)+.12*h)
    skin_samples = rgb[skin & (eye_distance>max(3,.18*w))]
    hair_samples = rgb[strand & (eye_distance>max(3,.30*w))]
    # For a partly hidden eye the growing edge can be several pixels beyond
    # the cut, but must be connected by the same source paint all the way.
    skin_distance = _paint_distance(rgb,skin_samples)
    other_distance = np.minimum(skin_distance,_paint_distance(rgb,hair_samples))
    white_paint = rgb[wh & (luma >= np.quantile(luma[wh],.35))]
    white_distance = _paint_distance(rgb,white_paint)
    iris_paint = rgb[ir & (kinds==2) & (luma < np.quantile(luma[ir],.80))]
    iris_distance = _paint_distance(rgb,iris_paint)
    strong = solid & vicinity & (allowed|strand) & ~upper & (other_distance>10)
    for role, d, competitor in ((1,white_distance,iris_distance),(2,iris_distance,white_distance)):
        same = strong & (d<=18) & (d+7<other_distance) & (d+4<competitor)
        seed = same & (kinds==role)
        if role==1:
            components,count = ndimage.label(same,structure=np.ones((3,3)))
            for idx in range(1,count+1):
                part = components==idx
                y,x = np.where(part)
                joins = ndimage.binary_dilation(part)&(kinds==2)
                # The iris can separate the two scleral wedges completely.
                # Admit the second wedge only along a supported outer iris arc.
                if (len(x)>=max(5,.025*len(ix)) and abs(np.median(x)-np.median(ix))>.38*w
                        and np.median(y)>=np.quantile(iy,.30) and joins.sum()>=max(3,.20*h)):
                    seed |= part
        reached = ndimage.binary_propagation(seed,mask=same,structure=np.ones((3,3)))
        kinds[reached & (kinds==0)] = role
    # Continue the lash to the exposed canthus. A nearby exposed skin sample
    # above the stroke distinguishes it from the line along an overhanging bang.
    above_y = np.maximum(0,(yy-max(2,round(.20*h))).astype(int))
    exposed_skin = skin_distance[above_y,xx] < 16
    fringe = (allowed & band & ~strand & (kinds!=2) & (kinds!=1) & exposed_skin
              & (luma < np.median(luma[wh])-55) & (other_distance>12))
    kinds[ndimage.binary_propagation(upper,mask=upper|fringe,structure=np.ones((3,3)))] = 6
    # A coarse fringe can own the entire inner white wedge. Look for an
    # actual light wedge between observed iris and exposed surrounding skin.
    # The skin-facing side distinguishes it from a highlight or a pale bang.
    if len(skin_samples):
        shades,counts = np.unique(skin_samples,axis=0,return_counts=True)
        tone = shades[counts.argmax()]
        skin_delta = np.linalg.norm(rgb-tone,axis=2)
        if counts.max() >= .12*len(skin_samples):
            bare = solid & (skin_delta<10)
            near_iris = ndimage.distance_transform_edt(kinds!=2)<=max(2,.32*w)
            light = (solid & vicinity & (allowed|strand) & near_iris & (kinds!=6)
                     & (white_distance<=16) & (white_distance+7<skin_delta) & (kinds!=2))
            patches,n = ndimage.label(light,structure=np.ones((3,3)))
            for idx in range(1,n+1):
                part = patches==idx
                y,x = np.where(part)
                rim = ndimage.binary_dilation(part,iterations=2)&~part
                lateral = abs(np.median(x)-np.median(ix))>.38*w
                if (lateral and len(x)>=max(5,.02*len(ix)) and np.ptp(y)>=.25*h
                        and np.count_nonzero(rim&bare)>=.3*h
                        and np.count_nonzero(rim&(kinds==2))>=.3*h):
                    kinds[part] = 1
            # At a tapered corner the source ink continues past the original
            # aperture. Trace the visible connected stroke along its tangent.
            stroke_cols = np.flatnonzero(upper.any(axis=0))
            for end in (stroke_cols,stroke_cols[::-1]):
                tip = end[0]
                inward = end[:max(5,round(.26*w))]
                line = np.polynomial.Polynomial.fit(inward,
                            [np.median(np.where(upper[:,x])[0]) for x in inward],1)
                outside = (xx-tip)*np.sign(end[1]-tip) <= 1
                narrow = (outside & (abs(xx-tip)<=max(3,.34*w))
                          & (abs(yy-line(xx))<=max(2,.13*h)))
                trace = (solid & allowed & narrow & ~strand & bare[above_y,xx]
                         & (kinds!=2) & (kinds!=1) & (skin_delta>45)
                         & (luma < np.median(luma[wh])-42))
                kinds[ndimage.binary_propagation(upper,mask=upper|trace,
                                                  structure=np.ones((3,3)))] = 6
            # Sparse lower ink follows the underside of the painted opening.
            # Require visible skin immediately below. This avoids collecting
            # a crossing bang, and leaves uncertain boundaries on the source.
            filled = np.isin(kinds,[1,2])
            active = np.flatnonzero(filled.any(axis=0))
            lower = np.interp(xx[0],active,len(ir)-1-filled[::-1,active].argmax(axis=0))
            below_y = np.minimum(len(ir)-1,yy+max(2,round(.13*h)))
            lower_band = ((xx>=active[0]) & (xx<=active[-1])
                          & (yy>=lower-1) & (yy<=lower+max(3,.12*h)))
            skin_below = (skin_delta[below_y,xx]<52) | ((skin_distance[below_y,xx]<12)
                          & (luma[below_y,xx]>.75*(tone@[.2126,.7152,.0722])))
            lateral_skin = np.isin(owners,tags.get("ears-l",[])+tags.get("ears-r",[]))
            lower_ink = (solid & (allowed|lateral_skin) & ~strand & (kinds==0) & lower_band & skin_below
                         & (skin_delta>20) & (luma < luma[below_y,xx]-13))
            marks,n = ndimage.label(lower_ink,structure=np.ones((3,3)))
            for idx in range(1,n+1):
                mark = marks==idx
                y,x = np.where(mark)
                if len(x)>=2 and np.ptp(x)>=np.ptp(y) and ndimage.binary_dilation(mark,iterations=2)[filled].any():
                    kinds[mark] = 5
    # Only detach a reflection if its connected luminous patch is surrounded
    # by iris, and a distinct darker ring separates it from the sclera.
    bright = (kinds==2) & (luma >= max(np.quantile(luma[ir],.80),np.quantile(luma[wh],.60)-12))
    labels,_ = ndimage.label(bright,structure=np.ones((3,3)))
    for label, box in enumerate(ndimage.find_objects(labels),1):
        match = labels==label
        if not 2 <= match.sum() <= .15*ir.sum() or box[0].start>np.median(iy):
            continue
        ring = ndimage.binary_dilation(match)&~match
        # A highlight can abut the upper rim. Require a contrasting boundary
        # and reject light directly connected to exterior scleral paint.
        open_white = (kinds==1) & (luma>=np.mean(luma[match])-12)
        if not (ring & open_white).any() and np.mean(luma[match])-np.mean(luma[ring])>=25:
            kinds[match] = 4
    return kinds
