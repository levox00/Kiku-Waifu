"""Separate painted eye materials when the iris, lash and both whites support an aperture."""
import numpy as np
from PIL import Image
from scipy import ndimage


def _luminance(rgb):
    return rgb @ np.array([.2126,.7152,.0722])


def _classify_eye(image, owners, iris, lash, face, existing_white=None):
    iris_mask, lash_mask = owners == iris, owners == lash
    y,x = np.where(iris_mask)
    if len(x) < 40 or not lash_mask.any():
        return None
    left,top,right,bottom = Image.fromarray(iris_mask).getbbox()
    width,height = right-left,bottom-top
    cx,cy = np.median(x),np.median(y)
    if min(width,height)<6:
        return None
    rgb = image[:,:,:3]
    solid = image[:,:,3] >= 240
    labels = [0,iris,lash,face]
    if existing_white is not None:
        labels.append(existing_white)
    allowed = np.isin(owners,labels) & solid
    skin_pixels = rgb[(owners==face) & solid]
    if not len(skin_pixels):
        return None
    tones, counts = np.unique(skin_pixels,axis=0,return_counts=True)
    if counts.max() < .50*counts.sum():
        return None
    skin = tones[counts.argmax()]
    skin_value = _luminance(skin)
    iris_value = np.median(_luminance(rgb[iris_mask]))
    if skin_value <= iris_value:
        return None
    packed = rgb.astype(np.int32) @ np.array([65536,256,1],np.int32)
    skin_color = int(skin.astype(int) @ [65536,256,1])
    values, counts = np.unique(packed[allowed],return_counts=True)
    minimum = max(4,round(.004*len(x)))
    palette = values[(counts>=minimum) & (values!=skin_color)]
    if len(palette)>48:
        return None
    # Seed only connected pigment interiors. Equally white light reflections
    # and sclera belong to different surfaces even when their RGB is identical.
    markers = np.zeros(owners.shape,np.uint8)
    whites = {}
    pupil_candidates = []
    iris_distance = ndimage.distance_transform_edt(~iris_mask)
    for color in palette:
        regions, _ = ndimage.label(allowed & (packed==color),structure=np.ones((3,3)))
        for idx,box in enumerate(ndimage.find_objects(regions),1):
            part = regions[box]==idx
            n = int(part.sum())
            if n < minimum:
                continue
            yy,xx = np.where(part)
            px,py = box[1].start+xx.mean(),box[0].start+yy.mean()
            level = _luminance(rgb[box][part][0])
            iris_share = np.mean(iris_mask[box][part])
            lash_share = np.mean(lash_mask[box][part])
            if iris_share >= .55:
                role = 2
                within = (left<box[1].start and box[1].stop<right and top<box[0].start and box[0].stop<bottom)
                if within and .004*len(x)<=n<=.17*len(x) and level>iris_value+.65*(skin_value-iris_value):
                    role = 4
                elif (within and .06*len(x)<=n<=.55*len(x) and abs(px-cx)<.22*width
                      and abs(py-cy)<.25*height and level+3<=iris_value):
                    pupil_candidates.append((box,part))
                markers[box][part] = role
            elif lash_share >= .32 and level+15 < skin_value:
                markers[box][part] = 5 if py>cy+.08*height else 6
            elif (level>skin_value+2 and n>=.025*len(x) and abs(py-cy)<.65*height
                  and abs(px-cx)<1.65*width and iris_distance[box][part].min()<=max(2,.1*width)
                  and (box[1].stop-box[1].start)<=3.5*width and (box[0].stop-box[0].start)<=2*height):
                sides = np.quantile(xx+box[1].start,[.1,.9])-cx
                whites.setdefault(int(color),[]).append((sides,box,part))
    pairs = [items for items in whites.values() if
             min(sides[0] for sides,_,_ in items)<-.32*width and max(sides[1] for sides,_,_ in items)>.32*width]
    if len(pairs)!=1 or not np.any(markers==6) or not np.any(markers==2):
        return None
    for _,box,part in pairs[0]:
        markers[box][part] = 1
    if len(pupil_candidates)==1:
        box,part = pupil_candidates[0]
        markers[box][part] = 3
    distance,indices = ndimage.distance_transform_edt(markers==0,return_indices=True)
    assigned = markers[tuple(indices)].copy()
    assigned[(distance>max(2,min(4,width*.025))) | ~allowed | (packed==skin_color)] = 0
    # Restore a skin-colored fringe erroneously included in a coarse provider eye.
    skin_fringe = (packed==skin_color) & (iris_mask | lash_mask) & (distance<=4)
    return assigned,skin_fringe,skin.tolist()


def refine_eyes(source, owners, material):
    tags = {}
    for index,(ident,name,*_) in enumerate(material,1):
        tags.setdefault(name.casefold(),[]).append((index,ident))
    revised = owners.copy()
    entries = list(material)
    order = [row[0] for row in entries]
    groups = {}
    if len(tags.get("face",[]))!=1:
        return revised,entries,order,groups
    face,face_id = tags["face"][0]
    for side in ("l","r"):
        iris_name,lash_name = "irides-"+side,"eyelash-"+side
        white_name = "eyewhite-"+side
        if (len(tags.get(iris_name,[]))!=1 or len(tags.get(lash_name,[]))!=1
                or len(tags.get(white_name,[]))>1):
            continue
        iris,iris_id = tags[iris_name][0]
        lash,lash_id = tags[lash_name][0]
        white = tags.get(white_name,[(None,None)])[0]
        if not face<iris<lash or (white[0] is not None and not face<white[0]<iris):
            continue
        anchors = (owners==iris)|(owners==lash)
        box = Image.fromarray(anchors).getbbox()
        if box is None:
            continue
        l,t,r,b = box
        pad = max(3,round(.12*(r-l)))
        box = max(0,l-pad),max(0,t-pad),min(source.width,r+pad),min(source.height,b+pad)
        if (box[2]-box[0])*(box[3]-box[1]) > .14*owners.size:
            continue
        window = np.s_[box[1]:box[3],box[0]:box[2]]
        result = _classify_eye(np.asarray(source.crop(box)),owners[window],iris,lash,face,white[0])
        if result is None:
            if white[0] is not None:
                # The provider can supply separate textured surfaces with no flat paint fields.
                # Keep those cuts when their visible bounds co-locate at this eye.
                region = owners[window]
                if all(np.any(region==i) for i in (white[0],iris,lash)) and np.sum(region==white[0])==np.sum(owners==white[0]):
                    groups[side] = {"parts":{"iris":iris_id,"upperLid":lash_id,"sclera":white[1]},
                                    "skinReceiver":face_id,"basis":"registered-eye-materials"}
            continue
        kinds,skin_fringe,skin = result
        revised[window][skin_fringe] = face
        ids = {"iris":iris_id,"upperLid":lash_id}
        if white[1] is not None:
            ids["sclera"] = white[1]
        for code,role,title in ((1,"sclera","eyewhite"),(2,"iris","irides"),(3,"pupil","pupil"),
                                (4,"highlights","eye highlights"),(5,"lowerLid","lower eyelid"),(6,"upperLid","eyelash")):
            selected = kinds==code
            if not selected.any():
                continue
            label = {1:white[0],2:iris,6:lash}.get(code)
            if label is None:
                suffix = "-"+role
                ident = (lash_id if code==5 else iris_id)+suffix
                ids[role] = ident
                entries.append((ident,title+"-"+side,None,None))
                label = len(entries)
            revised[window][selected] = label
        position = order.index(iris_id)
        iris_stack = [ids[k] for k in ("iris","pupil","highlights") if k in ids]
        order[position:position+1] = iris_stack if white[0] is not None else [ids["sclera"],*iris_stack]
        if "lowerLid" in ids:
            order.insert(order.index(lash_id),ids["lowerLid"])
        groups[side] = {"parts":ids,"skinReceiver":face_id,"skinRGB":skin,"basis":"paired-visible-pigments"}
    if len(groups)==2:
        return revised,entries,order,groups
    # Textured eyes may arrive behind the white or without a visible lash cut.
    # Use the visible eye and lash paint, then order just those surfaces by role.
    from services.generation.textured_eye import textured_eye
    rgb = np.asarray(source)
    labels = {name:[idx for idx,_ in rows] for name,rows in tags.items()}
    lashes = [idx for k in ("eyelash-l","eyelash-r") for idx in labels.get(k,[])]
    palette = rgb[np.isin(owners,lashes) & (rgb[:,:,3]>=240),:3].astype(float)
    for side in ("l","r"):
        if side in groups:
            continue
        names = ["irides-"+side,"eyewhite-"+side,"eyelash-"+side]
        if any(len(tags.get(name,[]))!=1 for name in names):
            continue
        (iris,iris_id),(white,white_id),(lash,lash_id) = [tags[n][0] for n in names]
        if min(white,iris,lash)<=face:
            continue
        box = Image.fromarray((owners==iris)|(owners==white)|(owners==lash)).getbbox()
        if box is None:
            continue
        l,t,r,b = box
        pad = max(4,round(.22*(b-t)))
        window = np.s_[max(0,t-pad):min(source.height,b+pad),max(0,l-pad):min(source.width,r+pad)]
        region = owners[window]
        if region.size > .14*owners.size:
            continue
        kinds = textured_eye(rgb[window],region,labels,iris,white,lash,face,palette)
        if kinds is None:
            continue
        ids = {"sclera":white_id,"iris":iris_id,"upperLid":lash_id}
        target = revised[window]
        # A previous coarse lash can include skin. Preserve unmatched original
        # pixels as unresolved rather than moving them with the recovered ink.
        target[(region==lash)&(kinds==0)] = 0
        for code,idx in ((1,white),(2,iris),(6,lash)):
            target[kinds==code] = idx
        if np.any(kinds==4):
            ids["highlights"] = iris_id+"-highlights"
            entries.append((ids["highlights"],"eye highlights-"+side,None,None))
            target[kinds==4] = len(entries)
        if np.any(kinds==5):
            ids["lowerLid"] = lash_id+"-lowerLid"
            entries.append((ids["lowerLid"],"lower eyelid-"+side,None,None))
            target[kinds==5] = len(entries)
        previous = {white_id,iris_id,lash_id}
        end = max(order.index(k) for k in previous)
        block = [ids[k] for k in ("sclera","iris","highlights","lowerLid","upperLid") if k in ids]
        order = [k for k in order[:end] if k not in previous]+block+order[end+1:]
        groups[side] = {"parts":ids,"skinReceiver":face_id,"basis":"registered-aperture-and-visible-lash"}
    return revised,entries,order,groups
