"""Screen a native rig for flat head-motion substitutes. No standalone professional PASS."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import json

import numpy as np
from PIL import Image, ImageDraw

from packages.runtime.pose import PoseEvaluator
from packages.runtime.render import RigRenderer


def affine_fit(rest, posed):
    a = np.column_stack((rest, np.ones(len(rest))))
    m, _, rank, _ = np.linalg.lstsq(a, posed, rcond=None)
    if rank != 3:
        raise ValueError("Head samples do not span a plane")
    residual = posed-a@m
    return m, float(np.sqrt(np.mean(np.sum(residual**2, axis=1))))


def triangle_changes(rest, posed, triangles):
    a, b = rest[triangles], posed[triangles]
    aa = (a[:,1:]-a[:,:1]).transpose(0,2,1)
    bb = (b[:,1:]-b[:,:1]).transpose(0,2,1)
    use = np.abs(np.linalg.det(aa)) > 1e-8
    if not use.any():
        return None
    jac = bb[use] @ np.linalg.inv(aa[use])
    sv = np.linalg.svd(jac, compute_uv=False)
    return {"flipped":int((np.linalg.det(jac)<0).sum()), "collapsed":int((sv[:,1]<1e-5).sum()),
            "maxStretch":float(sv[:,0].max()), "minStretch":float(sv[:,1].min())}


def screen(axis, affine_rms, diagonal, parent_only, max_own_px, triangles):
    reasons = []
    if axis != "ParamAngleZ":
        if affine_rms <= max(1e-5, diagonal*1e-5):
            reasons.append("GLOBAL_AFFINE_ONLY")
        if parent_only and max_own_px < 1e-5:
            reasons.append("SHARED_PARENT_ONLY")
    if any(t["flipped"] or t["collapsed"] for t in triangles):
        reasons.append("FOLDED_OR_COLLAPSED_TRIANGLES")
    return reasons


def _role_geometry(neutral, state, parent, mesh, ident, global_map):
    a,b = neutral.meshes[ident].vertices,state.meshes[ident].vertices
    predicted = np.column_stack((a,np.ones(len(a)))) @ global_map
    own = np.linalg.norm(b-parent.meshes[ident].vertices,axis=1)
    size = np.ptp(a,axis=0)
    return {"mesh":ident, "parent":mesh.get("deformerId"), "opacity":state.meshes[ident].opacity,
            "drawOrder":mesh["drawOrder"],"clipping":mesh.get("maskMeshIds",[]),
            "centroidDelta":(b-a).mean(axis=0).tolist(),
            "sizeRatio":np.divide(np.ptp(b,axis=0),size,out=np.ones(2),where=size>0).tolist(),
            "afterGlobalAffineRmsPx":float(np.sqrt(np.mean(np.sum((b-predicted)**2,axis=1)))),
            "ownKeyformMaxPx":float(own.max()),
            "triangles":triangle_changes(a,b,mesh["triangles"])}


def _visible_material(renderer, pose, selected):
    remaining=np.ones(renderer.size[::-1],dtype=np.float32)
    material = np.zeros_like(remaining) if selected else None
    stats={}
    for ident,image in renderer.posed_planes(pose,front_first=True):
        a=np.asarray(image.getchannel("A"),dtype=np.float32)/255
        visible=a*remaining
        stats[ident]={"soloAlphaArea":float(a.sum()),"visibleAlphaArea":float(visible.sum())}
        if material is not None and ident in selected:
            material += visible
        remaining*=1-a
    if material is None:
        return stats, None
    y,x = np.nonzero(material > 8/255)
    bounds = [int(x.min()), int(y.min()), int(x.max())+1, int(y.max())+1] if x.size else None
    return stats, {"meshes":sorted(selected), "visibleAlphaArea":float(material.sum()),
                   "pixelsAbove8of255":int(x.size), "boundsXYXY":bounds,
                   "heightPx":bounds[3]-bounds[1] if bounds else 0}


def visibility(renderer, pose):
    return _visible_material(renderer, pose, ())[0]


def interaction_response(neutral, driven, turned, combined, visible_area):
    """Test both response channels on each drawable that responds in the frontal pose."""
    rows = []
    for ident, base in neutral.meshes.items():
        def magnitude(first, second):
            return (float(np.abs(first.vertices-second.vertices).max(initial=0)),
                    abs(first.opacity-second.opacity))
        front = magnitude(base, driven.meshes[ident])
        side = magnitude(turned.meshes[ident], combined.meshes[ident])
        if max(front) <= 1e-5 and max(side) <= 1e-5:
            continue
        lost = [label for label, src, dst in zip(("vertices", "opacity"), front, side)
                if src > 1e-5 and dst <= 1e-5]
        status = "MEASURED"
        if lost:
            # A hidden profile variant can legitimately hand over to another mesh.
            if max(visible_area(ident, 0), visible_area(ident, 1)) < 1:
                status = "SUBPIXEL_FRONT"
            elif max(visible_area(ident, 2), visible_area(ident, 3)) < 1:
                status = "SUBPIXEL_TURNED"
            else:
                status = "LOST_DRIVER_RESPONSE"
        rows.append({"mesh": ident, "neutralVertexEffectPx": front[0], "turnedVertexEffectPx": side[0],
                     "neutralOpacityEffect": front[1], "turnedOpacityEffect": side[1],
                     "lostChannels": lost, "status": status})
    return rows


def audit(project,out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    rig=project.rig
    roles={r["id"]:r["role"] for r in project.graph["regions"]}
    layers={l["id"]:roles[l["regionId"]] for l in rig["layers"]}
    face_roles=("face","skin_head","forehead","cheek","jaw","chin","eye","iris","pupil","lash","lid",
                "brow","nose","mouth","lip","tooth","teeth","tongue","ear","blush")
    meshes={m["id"]:m for m in rig["meshes"]}
    neck_meshes = {ident for ident,m in meshes.items() if layers[m["layerId"]] == "neck"}
    facial=[k for k,m in meshes.items() if layers[m["layerId"]].startswith(face_roles)]
    if len(facial)<2:
        raise ValueError("Insufficient named face regions for a head study")
    evaluator=PoseEvaluator(rig)
    neutral=evaluator.evaluate({})
    rest=np.concatenate([neutral.meshes[k].vertices for k in facial])
    diagonal=float(np.linalg.norm(np.ptp(rest,axis=0)))
    renderer=RigRenderer(rig,project.assets)
    params={p["id"]:p for p in rig["parameters"]}
    summary={}
    previews=[]
    crop_points=[rest]
    for axis in ("ParamAngleX","ParamAngleY","ParamAngleZ"):
        if axis not in params:
            summary[axis]={"status":"MISSING"}
            continue
        # Counterfactual: apply exactly the same parent hierarchy, omit only direct
        # mesh keys for the axis being measured. No mutation of the project.
        counter=deepcopy(rig)
        counter["keyforms"]=[k for k in counter["keyforms"] if axis not in k["coordinates"]]
        parent=PoseEvaluator(counter)
        p=params[axis]
        keys=sorted({p["minimum"],p["default"],p["maximum"]}|
                    {k["coordinates"][axis] for k in rig["keyforms"]+rig.get("deformerKeyforms",[]) if axis in k["coordinates"]})
        samples=sorted(set(keys)|{(u+v)/2 for u,v in zip(keys,keys[1:])})
        measurements=[]
        pictures=[]
        for value in samples:
            pose={axis:value}
            actual=evaluator.evaluate(pose)
            inherited=parent.evaluate(pose)
            positions=np.concatenate([actual.meshes[k].vertices for k in facial])
            matrix,rms=affine_fit(rest,positions)
            regions=defaultdict(list)
            for ident,m in meshes.items():
                regions[layers[m["layerId"]]].append(_role_geometry(neutral,actual,inherited,m,ident,matrix))
            own=max(float(np.linalg.norm(actual.meshes[k].vertices-inherited.meshes[k].vertices,axis=1).max()) for k in facial)
            parents={meshes[k].get("deformerId") for k in facial}
            own_visibility=any(abs(actual.meshes[k].opacity-inherited.meshes[k].opacity)>1e-5 for k in meshes)
            reasons=screen(axis,rms,diagonal,len(parents)==1 and not own_visibility,own,
                           [m["triangles"] for group in regions.values() for m in group if m["mesh"] in facial and m["triangles"]])
            measurements.append({"value":value,"affineRmsPx":rms,"affine":matrix.tolist(),
                                 "faceOwnMaxPx":own,"regions":dict(regions),
                                 "reject":reasons if value!=p["default"] else []})
            endpoint = value in (p["minimum"],p["default"],p["maximum"])
            if axis == "ParamAngleY" or endpoint:
                stats, neck = _visible_material(renderer, pose, neck_meshes if axis == "ParamAngleY" else ())
                if axis == "ParamAngleY":
                    if neck is not None:
                        neck["maxVertexTravelPx"] = max(float(np.max(np.linalg.norm(
                            actual.meshes[k].vertices-neutral.meshes[k].vertices,axis=1),initial=0)) for k in neck_meshes)
                        neck["maxOpacityChange"] = max(abs(actual.meshes[k].opacity-neutral.meshes[k].opacity) for k in neck_meshes)
                    measurements[-1]["neckSurface"] = neck if neck is not None else {"status":"NO_NECK_MATERIAL"}
                if endpoint:
                    measurements[-1]["rasterVisibility"] = stats
            if endpoint:
                image=renderer.frame(pose).image
                crop_points.append(np.concatenate([actual.meshes[k].vertices for k in meshes
                    if k in facial or layers[meshes[k]["layerId"]].startswith("hair_front")]))
                pictures.append((f'{axis} {value:g}',image))
        previews.append(pictures)
        summary[axis]={"keys":keys,"samples":measurements}
    board=Image.new("RGB",(750,len(previews)*250),"#eceef1")
    draw=ImageDraw.Draw(board)
    all_points=np.concatenate(crop_points)
    lo=np.floor(all_points.min(0)-4).astype(int)
    hi=np.ceil(all_points.max(0)+4).astype(int)
    zoom=min(235/(hi[0]-lo[0]),220/(hi[1]-lo[1]))
    size=tuple(np.maximum(1,np.rint((hi-lo)*zoom).astype(int)))
    for row,pictures in enumerate(previews):
        for col,(caption,image) in enumerate(pictures):
            x,y=col*250+8,row*250+5
            draw.text((x,y),caption,fill="#263038")
            tile=image.crop((*lo,*hi)).resize(size,Image.Resampling.NEAREST)
            board.paste(tile,(x+(235-size[0])//2,y+20),tile)
    board.save(out/"head-axes.png")
    rejected=sorted({r for axis in summary.values() for s in axis.get("samples",[]) for r in s["reject"]})
    interactions=[]
    coverage_cache={}
    def area(values, ident):
        key=tuple(sorted(values.items()))
        if key not in coverage_cache:
            coverage_cache[key]=visibility(renderer,values)
        return coverage_cache[key][ident]["visibleAlphaArea"]
    canonical_drivers = ("ParamEyeLOpen","ParamEyeROpen","ParamEyeLSmile","ParamEyeRSmile",
                         "ParamEyeBallX","ParamEyeBallY","ParamMouthOpenY","ParamMouthForm",
                         "ParamBrowLY","ParamBrowRY","ParamAngleZ","ParamBodyAngleX","ParamBodyAngleY","ParamBodyAngleZ")
    secondary = sorted({p for group in rig.get("physicsGroups",[]) for p in group["outputs"] if p in params})
    for head in ("ParamAngleX","ParamAngleY"):
        if head not in params:
            continue
        for driver in dict.fromkeys((*canonical_drivers,*secondary)):
            if driver == head:
                continue
            if driver not in params:
                interactions.append({"head":head,"driver":driver,"status":"UNAVAILABLE"})
                continue
            limits=params[driver]
            for extreme in sorted({limits["minimum"],limits["maximum"]}-{limits["default"]}):
                single=evaluator.evaluate({driver:extreme})
                for h in (params[head]["minimum"],params[head]["maximum"]):
                    turned=evaluator.evaluate({head:h})
                    both=evaluator.evaluate({head:h,driver:extreme})
                    poses=({}, {driver:extreme}, {head:h}, {head:h,driver:extreme})
                    responses=interaction_response(neutral,single,turned,both,lambda ident,i: area(poses[i],ident))
                    lost=any(row["status"]=="LOST_DRIVER_RESPONSE" for row in responses)
                    if lost and "LOST_DRIVER_RESPONSE" not in rejected:
                        rejected.append("LOST_DRIVER_RESPONSE")
                    metrics={k:max((row[k] for row in responses),default=0.) for k in
                             ("neutralVertexEffectPx","turnedVertexEffectPx","neutralOpacityEffect","turnedOpacityEffect")}
                    interactions.append({"head":head,"value":h,"driver":driver,"at":extreme,
                        "mode":"static-output-intervention" if driver in secondary else "parameter",
                        **metrics,"drawables":responses,
                        "status":"LOST_DRIVER_RESPONSE" if lost else ("MEASURED" if responses else "NO_RESPONSE")})
    for driver in ("ParamEyeLOpen","ParamEyeROpen","ParamMouthOpenY"):
        probed=[row for row in interactions if row["driver"]==driver and "at" in row]
        if probed and all(row["status"]=="NO_RESPONSE" for row in probed):
            rejected.append(f"DRIVER_WITHOUT_RESPONSE:{driver}")
    result={"scope":"native mesh geometry; units are parameter values and canvas pixels",
            "rig":rig["revisionId"],"faceMeshes":len(facial),"axes":summary,
            "status":"REJECTED" if rejected else "UNVERIFIED","reasons":rejected,
            "interactions":interactions,"teacherRange":"UNKNOWN","referenceComparison":"NOT_RUN","visualAcceptance":"NOT_ESTABLISHED"}
    (out/"geometry.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    return result
