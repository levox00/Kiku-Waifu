"""Split visible, flat-painted hair at supported pigment and outline boundaries."""
import numpy as np
from PIL import Image
from scipy import ndimage


def _contoured_fields(parts, pixels, paints):
    # A two-tone dye or a smooth shadow can have large flat areas on each
    # side. Require a third ink outside their interpolation at a shared seam.
    for i,(first,_) in enumerate(paints,1):
        rim = ndimage.binary_dilation(parts==i)
        neighbors = np.unique(parts[rim])
        for j in neighbors[neighbors>i]:
            seam = (rim & (parts==j)) | (ndimage.binary_dilation(parts==j) & (parts==i))
            second = paints[j-1][0]
            def rgb(value):
                return np.array([int(value)>>16,(int(value)>>8)&255,int(value)&255],dtype=np.float32)
            a,b = rgb(first),rgb(second)
            samples = ndimage.binary_dilation(seam) & ((parts==i) | (parts==j))
            shades = pixels[samples,:3].astype(np.float32)
            delta = b-a
            t = ((shades-a)@delta / (delta@delta)).clip(0,1)
            distance = np.max(np.abs(shades-a-t[:,None]*delta),axis=1)
            if np.mean(distance >= 14) < .45:
                return False
    return True


def _paint_fields(rgba, context):
    pixels = np.asarray(rgba)
    visible = pixels[:,:,3] > 0
    solid = pixels[:,:,3] >= 240
    count = int(solid.sum())
    if count < 256:
        return None
    rgb = pixels[:,:,:3].astype(np.uint32)
    colors = (rgb[:,:,0]<<16) | (rgb[:,:,1]<<8) | rgb[:,:,2]
    values, counts = np.unique(colors[solid],return_counts=True)
    radius = max(2, round(np.sqrt(count)*.012))
    paints = []
    substantial = counts >= count*.08
    for value, n in zip(values[substantial],counts[substantial]):
        fill = (colors==value) & solid
        # Thin contours and painted lines may be frequent without having a broad interior.
        if (ndimage.distance_transform_edt(np.pad(fill,1))[1:-1,1:-1] > radius).sum() >= .25*n:
            paints.append((value,fill))
    if not paints or sum(f.sum() for _,f in paints) < .55*count:
        return None

    markers = np.zeros(visible.shape,np.int32)
    if len(paints) > 1:
        # Each substantial flat field stays together across foreground occluders.
        for i,(_,fill) in enumerate(paints,1):
            markers[fill] = i
    else:
        base,fill = paints[0]
        # At a single pigment, find islands enclosed by contour inks observed at
        # the material boundary. Interior highlights remain traversable.
        band = visible & ~ndimage.binary_erosion(visible,iterations=radius)
        edge_colors, freq = np.unique(colors[band],return_counts=True)
        inks = edge_colors[(edge_colors!=base) & (freq >= .02*freq.sum())]
        if not len(inks):
            return None
        barrier = np.isin(colors,inks) & visible
        traversable = visible & ~ndimage.binary_dilation(barrier,iterations=1)
        islands, _ = ndimage.label(traversable)
        areas = np.bincount(islands[fill])
        selected = np.flatnonzero(areas >= .035*count)
        for i, island in enumerate(selected[selected!=0],1):
            markers[fill & (islands==island)] = i
    if not 2 <= markers.max() <= 12:
        return None
    # Assign boundaries only within the same connected visible material.
    # Disconnected specks without an evidenced interior stay with the parent.
    islands, _ = ndimage.label(visible)
    out = np.zeros_like(markers)
    for index,box in enumerate(ndimage.find_objects(islands),1):
        inside = islands[box] == index
        seeds = np.where(inside,markers[box],0)
        ids = np.unique(seeds[seeds>0])
        if len(ids) == 1:
            out[box][inside] = ids[0]
        elif len(ids) > 1:
            from skimage.segmentation import watershed
            # Geodesic distance cannot cross holes or an occluding face.
            assigned = watershed(np.zeros(inside.shape,np.uint8),seeds,mask=inside)
            out[box][inside] = assigned[inside]
    if len(paints)>1 and not _contoured_fields(out,pixels,paints):
        return None
    front = None
    if len(paints) == 2:
        from services.generation.outline_junction import resolve_shared_outline
        front = resolve_shared_outline(out, np.asarray(context), paints)
    return out, front


def split_visible_hair(cutouts, parents, *, source=None):
    for ident, name, bounds, rgba in cutouts:
        split = None
        if name.casefold() in {"front hair","back hair","hair"}:
            x, y = bounds["x"], bounds["y"]
            context = source.crop((x,y,x+rgba.width,y+rgba.height)) if source is not None else rgba
            split = _paint_fields(rgba, context)
        if split is None:
            yield ident,name,bounds,rgba
            continue
        fields, front = split
        visible = np.asarray(rgba.getchannel("A"))>0
        draw_order = sorted(np.unique(fields[visible]), key=lambda label: label == front)
        for label in draw_order:
            selected = visible & (fields==label)
            box = Image.fromarray(selected).getbbox()
            x,y,r,b = box
            pixels = np.asarray(rgba)[y:b,x:r].copy()
            pixels[~selected[y:b,x:r]] = 0
            child = ident if label==0 else f"{ident}-f{label:02}"
            title = f"{name} - Rest" if label==0 else f"{name} - {label:02}"
            parents[child] = {"sourceLayerId":ident,"selection":"residual" if label==0 else "visible-paint-field"}
            if label == front:
                parents[child]["inferredInFrontOf"] = f"{ident}-f{3-front:02}"
                parents[child]["depthEvidence"] = "visible-stroke-junction"
            yield child,title,{"x":bounds["x"]+x,"y":bounds["y"]+y,"width":r-x,"height":b-y},Image.fromarray(pixels)
