"""Local mouth travel in original image coordinates, using an observed closed seam."""
import numpy as np


def mouth_curves(group):
    left, top, right, bottom = group["panel"]
    x = np.arange(left, right)
    sample = np.asarray(group["seamY"], dtype=float)
    start = group["seamLeft"]
    if len(sample) < 3 or not (left <= start < start + len(sample) <= right):
        raise ValueError("Mouth seam lies outside its panel")
    if not np.isfinite(sample).all() or sample.min() <= top or sample.max() >= bottom-1:
        raise ValueError("Invalid closed mouth contour")
    center = np.interp(x, start + np.arange(len(sample)), sample)
    position = (x - start) / (len(sample) - 1)
    # Corners share a point at every opening. The lower lip travels farther.
    arc = np.maximum(0., 4 * position * (1 - position))
    up = np.minimum(.145 * len(sample) * arc, .60 * (center - top))
    down = np.minimum(.32 * len(sample) * arc, .62 * (bottom - 1 - center))
    return center, up, down


def lip_positions(group, opening, side):
    left, _, right, _ = group["panel"]
    x = np.arange(left,right)
    center, up, down = mouth_curves(group)
    start = group["seamLeft"]
    stop = start + len(group["seamY"])-1
    mid = (start+stop)/2
    dx = np.interp(x,[x[0],start,stop,x[-1]],[0,(mid-start)*.20,(mid-stop)*.20,0])
    ease = np.interp(x,[x[0],start,stop,x[-1]],[0,1,1,0])
    base = (np.median(group["seamY"])-center)*ease
    return x+opening*dx, center+opening*(base-up if side=="upper" else base+down)


def mouth_backings(size, group):
    left, top, right, bottom = group["panel"]
    x = np.arange(left,right)
    y = np.arange(top, bottom)[:, None]
    cavity_top = np.full(x.shape,np.inf)
    cavity_bottom = np.full(x.shape,-np.inf)
    skin_top = cavity_top.copy()
    skin_bottom = cavity_bottom.copy()
    start = group["seamLeft"]-left
    end = start+len(group["seamY"])-1
    # Sample the two moving edges in destination coordinates. This includes
    # the jaw shift and narrowing, plus the neighboring antialias samples.
    steps = max(3,int(np.ceil(.45*(end-start))))
    for opening in np.linspace(0,1,steps):
        tx,up = lip_positions(group,opening,"upper")
        _,down = lip_positions(group,opening,"lower")
        lower = np.interp(x,tx,down)
        upper = np.interp(x,tx,up)
        corners = (x >= tx[start]-1) & (x <= tx[end]+1)
        np.minimum(cavity_top,upper-2,out=cavity_top,where=corners)
        np.maximum(cavity_bottom,lower+2,out=cavity_bottom,where=corners)
        np.minimum(skin_top,upper-2,out=skin_top)
        np.maximum(skin_bottom,lower+2,out=skin_bottom)
    cavity = (y >= cavity_top) & (y <= cavity_bottom)
    seam_band = (y >= skin_top) & (y <= skin_bottom)
    def canvas(tile):
        result = np.zeros(size[::-1],bool)
        result[top:bottom,left:right] = tile
        return result
    return canvas(cavity),canvas(seam_band & ~cavity)
