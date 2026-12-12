"""Layer-bound lid mesh targets and clipping contours for Cubism authoring."""
import numpy as np
from PIL import Image
from packages.runtime.pose import MeshPose,_tracks,_weighted_forms
from packages.runtime.render import render_layer_mesh


def _opening_keys(eye, roles):
    probes = {}
    for role in roles:
        l,t,r,b = eye.tiles[role].getbbox()
        x = np.arange(l,r)+.5
        probes[role] = np.array([(i,j) for j in (t,b) for i in x])+eye.origin

    def geometry(value):
        closure = 1-value
        _,_,top,bottom = eye.curves(closure)
        return np.concatenate([top,bottom,*(eye.lid_vertices(role,p,closure).ravel()
                                           for role,p in probes.items())])

    # At .15 open the lower lash stops fading; at .85 the neutral fringe
    # starts opening. Subdivide only where linear key interpolation loses travel.
    keys = [0.,.15,.85,1.]
    def refine(a,b,left,right):
        mid = (a+b)/2
        actual = geometry(mid)
        if np.max(np.abs(actual-(left+right)/2))<=.08:
            return []
        return refine(a,mid,left,actual)+[mid]+refine(mid,b,actual,right)
    return sorted(keys+[k for a,b in zip(keys,keys[1:]) for k in refine(a,b,geometry(a),geometry(b))])


def _curve_indices(x, curves, tolerance):
    """Keep enough sampled columns to bound linear error on every curve."""
    keep = [0]
    pending = [(0,len(x)-1)]
    while pending:
        left,right = pending.pop()
        if right>left+1:
            t = (x[left+1:right]-x[left])/(x[right]-x[left])
            estimate = curves[:,left,None]*(1-t)+curves[:,right,None]*t
            errors = np.max(np.abs(curves[:,left+1:right]-estimate),axis=0)
            worst = int(errors.argmax())
            if errors[worst]>tolerance:
                middle = left+1+worst
                pending.extend([(middle,right),(left,middle)])
                continue
        keep.append(right)
    return np.array(keep)


def _lid_mesh(eye, role, layer, keys, parameter, draw_order):
    l,t,r,b = eye.tiles[role].getbbox()
    ink = np.asarray(eye.tiles[role].getchannel("A"))[:,l:r]>0
    valid = np.flatnonzero(ink.any(axis=0))
    centers = np.arange(l,r)+.5
    local_x = np.r_[l,centers,r]
    x = local_x+eye.origin[0]
    # Follow the opaque stroke, including stray owned pixels. Cover each
    # source texel up to both of its boundaries, even along a steep lash.
    def envelope(values, limit, outward):
        middle = np.interp(centers,centers[valid],values[valid])
        neighborhood = np.lib.stride_tricks.sliding_window_view(np.pad(middle,(1,1),mode="edge"),3)
        edge = np.max(outward*neighborhood,axis=1)*outward
        edge = np.minimum(outward*edge+1.5,outward*limit)*outward
        return np.interp(local_x,centers,edge)+eye.origin[1]
    top = envelope(ink.argmax(axis=0),t,-1)
    bottom = envelope(ink.shape[0]-ink[::-1].argmax(axis=0),b,1)
    edges = np.vstack([np.column_stack((x,top)),np.column_stack((x,bottom))])
    probe_keys = sorted(set(keys+[(a+b)/2 for a,b in zip(keys,keys[1:])]))
    curves = np.stack([eye.lid_vertices(role,edges,1-v)[:,1].reshape(2,-1) for v in probe_keys])
    if role=="lowerLid" and not eye.traced_aperture:
        # This material style only fades its stationary lower rim.
        top[:] = t+eye.origin[1]
        bottom[:] = b+eye.origin[1]
        indices = np.array([0,len(x)-1])
        curves = np.broadcast_to(np.stack((top,bottom)),curves.shape)
    else:
        indices = _curve_indices(x,curves.reshape(-1,len(x)),.09)
    x = x[indices]
    # Each vertical column is affine in Y. Splitting a bilinear cell into
    # triangles adds at most a quarter of its cross-term in vertical error.
    top,bottom = top[indices],bottom[indices]
    stretches = (curves[:,1,indices]-curves[:,0,indices])/(bottom-top)
    heights = bottom-top
    max_height = np.maximum(heights[:-1],heights[1:])
    cross = np.abs(np.diff(stretches,axis=1))*max_height
    cells = np.maximum(1,np.ceil(cross.max(axis=0)/(.11*4)).astype(int))
    counts = np.maximum(np.r_[cells[0],cells],np.r_[cells,cells[-1]])
    offsets = np.r_[0,np.cumsum(counts+1)]
    rest = np.vstack([np.column_stack((np.full(n+1,xx),np.linspace(lo,hi,n+1)))
                      for xx,lo,hi,n in zip(x,top,bottom,counts)])
    triangles = []
    for i,(left,right) in enumerate(zip(counts,counts[1:])):
        a = b = 0
        while a<left or b<right:
            p,q = int(offsets[i]+a),int(offsets[i+1]+b)
            if b<right and (b+1)*left<=(a+1)*right:
                triangles.append([p,q,q+1])
                b += 1
            else:
                triangles.append([p,q,p+1])
                a += 1
    box = layer["bounds"]
    uv = (rest-[box["x"],box["y"]])/[box["width"],box["height"]]
    mesh = {"id":layer["id"],"layerId":layer["id"],"vertices":rest.round(6).tolist(),
            "uvs":uv.round(9).tolist(),"triangles":triangles,"drawOrder":draw_order}
    forms = []
    for value in keys:
        positions = eye.lid_vertices(role,rest,1-value)
        form = {"meshId":mesh["id"],"coordinates":{parameter:value},"positions":positions.round(6).tolist()}
        if role=="lowerLid":
            form["opacity"] = min(1.,value/.15)
        forms.append(form)
    return mesh,forms


def eye_keyforms(rig, sides):
    layers = {row["id"]:row for row in rig.manifest["import"]["layers"]}
    order = {key:i for i,key in enumerate(layers)}
    result = {"format":"apex.eye-keyforms/v1","space":"source-pixels-edges-xy-down",
              "canvas":list(rig.size),"sourceSha256":rig.manifest["sourceSha256"],
              "importSha256":rig.manifest["import"]["sha256"],"eyes":{}}
    for side in sides:
        eye = rig.eyes[side]
        parts = rig.ids[side]
        roles = [role for role in ("upperLid","lowerLid",*eye.upper_extensions)
                 if role in parts and eye.tiles[role].getbbox()]
        parameter = "ParamEye"+side.upper()+"Open"
        keys = _opening_keys(eye,roles)
        data = {"parameter":{"id":parameter,"minimum":0,"maximum":1,"default":1},
                "layersByRole":{role:layers[key] for role,key in parts.items()},"meshes":[],"keyforms":[]}
        for role in roles:
            key = parts[role]
            mesh,forms = _lid_mesh(eye,role,layers[key],keys,parameter,order[key])
            data["meshes"].append(mesh)
            data["keyforms"].extend(forms)
        x = np.arange(eye.size[0])+.5+eye.origin[0]
        edges = np.array([eye.curves(1-v)[2:] for v in keys])+eye.origin[1]
        # A mask has its own moving edges; interior artwork keeps its UVs.
        columns = np.union1d(_curve_indices(x,edges.reshape(-1,len(x)),.08),
                             _curve_indices(x,edges[-1],1e-7))
        data["aperture"] = {"clips":[parts[r] for r in ("sclera","iris","pupil","highlights") if r in parts],
                            "columnsX":x[columns].tolist(),
                            "keys":[{"value":v,"upperY":edges[i,0,columns].round(6).tolist(),
                                     "lowerY":edges[i,1,columns].round(6).tolist()} for i,v in enumerate(keys)]}
        result["eyes"][side] = data
    return result


class EyeKeyformPlayback:
    """Pose the registered PSD using the same mesh targets delivered to the modeler."""
    def __init__(self, rig, document):
        if (document["format"]!="apex.eye-keyforms/v1" or list(rig.size)!=document["canvas"]
                or document["importSha256"]!=rig.manifest["import"]["sha256"]
                or document["sourceSha256"]!=rig.manifest["sourceSha256"]):
            raise ValueError("Eye keyforms belong to a different artwork revision")
        self.rig = rig
        self.eyes = document["eyes"]
        self.tracks = _tracks([form for data in self.eyes.values() for form in data["keyforms"]],"meshId")

    def replacements(self, openings):
        changed = {}
        for side,value in openings.items():
            if not 0<=value<=1:
                raise ValueError("Eye opening must be between zero and one")
            data = self.eyes[side]
            eye = self.rig.eyes[side]
            if value==1:
                continue
            x = np.arange(eye.size[0])+.5+eye.origin[0]
            yy = np.arange(eye.size[1])[:,None]
            aperture = data["aperture"]
            keys = aperture["keys"]
            levels = [k["value"] for k in keys]
            i = int(np.clip(np.searchsorted(levels,value),1,len(levels)-1))
            t = (value-levels[i-1])/(levels[i]-levels[i-1])
            def boundary(name):
                curve = (1-t)*np.array(keys[i-1][name])+t*np.array(keys[i][name])
                return np.interp(x,aperture["columnsX"],curve)-eye.origin[1]
            coverage = np.clip(np.minimum(yy+1,boundary("lowerY"))-np.maximum(yy,boundary("upperY")),0,1)
            for role,layer in data["layersByRole"].items():
                if layer["id"] in aperture["clips"]:
                    tile = eye.tiles[role].copy()
                    tile.putalpha(Image.fromarray(np.rint(np.asarray(tile.getchannel("A"))*coverage).astype(np.uint8)))
                    changed[layer["id"]] = eye.origin,tile
            for mesh in data["meshes"]:
                ident = mesh["id"]
                forms = list(_weighted_forms(self.tracks[ident],{data["parameter"]["id"]:value}))
                state = MeshPose(sum(points*w for points,_,w in forms),
                                 sum((1 if alpha is None else alpha)*w for _,alpha,w in forms))
                changed[ident] = eye.origin,render_layer_mesh(mesh,state,self.rig.layers[ident][1],eye.origin,eye.size)
        return changed

    def frame(self,openings):
        return self.rig.composite(self.replacements(openings))
