"""Rehearse the two local lip warps on the assembled PSD and export Cubism guides."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from scipy import ndimage

from services.generation.assembled_artwork import AssembledArtwork
from services.generation.mouth_opening import mouth_curves, lip_positions


class AssembledMouth(AssembledArtwork):
    def __init__(self, directory):
        super().__init__(directory)
        self.group = self.manifest.get("mouthGroup")
        if not self.group:
            raise ValueError("This artwork has no measured closed mouth")
        self.parts = self.group["parts"]
        cavity = next((b for b in self.manifest["bindings"] if b.get("mouthSeam")==self.parts["seam"]),None)
        if not cavity:
            raise ValueError("Prepare and assemble a mouth cavity before opening the lips")
        self.covered_seam = cavity.get("paletteSource")==self.parts["seam"]
        self.panel = self.group["panel"]
        l,t,r,b = self.panel
        self.x = np.arange(l,r)
        self.y = np.arange(t,b)
        self.center,_,_ = mouth_curves(self.group)
        self.faces = {}
        self.empty = Image.new("RGBA",(1,1))
        for side, roles in (("upper",("upperSkin","upperRim")), ("lower",("lowerSkin","lowerRim","lowerLipMark"))):
            plane = Image.new("RGBA",(r-l,b-t))
            for role in roles:
                if role in self.parts:
                    box,tile = self.layers[self.parts[role]]
                    plane.alpha_composite(tile,(box[0]-l,box[1]-t))
            self.faces[side] = np.asarray(plane.convert("RGBa"))

    def positions(self, opening, side):
        """One projected position per source column of the resting seam."""
        return lip_positions(self.group,opening,side)

    def horizontal_weight(self, y, side):
        edge = self.y[0] if side=="upper" else self.y[-1]
        _, extreme = self.positions(1,side)
        limit = extreme.min()-2 if side=="upper" else extreme.max()+2
        return np.clip((y-edge)/(limit-edge),0.,1.)

    def vertical_joints(self, seam, target, side):
        edge = self.y[0] if side=="upper" else self.y[-1]
        direction = -1 if side=="upper" else 1
        band = np.minimum(.24*len(self.group["seamY"]),
                          np.minimum(.7*np.abs(edge-target),.5*np.abs(edge-seam)))
        return edge,direction,seam+direction*band,target+direction*band

    def warp(self, opening, side):
        # Invert the horizontal warp and then the column-wise vertical warp.
        # All image samples are premultiplied to retain clean ink edges.
        tx, ty = self.positions(opening,side)
        sx = np.stack([np.interp(self.x,self.x+(tx-self.x)*weight,self.x)
                       for weight in self.horizontal_weight(self.y,side)])
        seam = np.interp(sx,self.x,self.center)
        target = np.interp(sx,self.x,ty)
        # Carry the lip pigment and nearby crease together. Let the skin
        # farther from the mouth absorb the stretch against the fixed cheek.
        edge,direction,rest_joint,joint = self.vertical_joints(seam,target,side)
        target_y = self.y[:,None]
        sy = np.where(direction*(target_y-joint)<=0, target_y-target+seam,
                      edge+(target_y-edge)*(rest_joint-edge)/(joint-edge))
        coords = np.array([sy-self.y[0],sx-self.x[0]])
        rgba = self.faces[side]
        warped = np.stack([ndimage.map_coordinates(a,coords,order=1,mode="grid-constant")
                           for a in rgba.transpose(2,0,1)],axis=-1)
        return Image.frombytes("RGBa",(len(self.x),len(self.y)),warped.tobytes()).convert("RGBA")

    def replacements(self, opening):
        if not 0 <= opening <= 1:
            raise ValueError("Mouth opening must be between zero and one")
        if not opening:
            return {}
        replacements = {key:((0,0),self.empty) for role,key in self.parts.items() if role!="seam"}
        if self.covered_seam:
            ident = self.parts["seam"]
            box,layer = self.layers[ident]
            weight = max(0.,1-opening/.12)
            faded = layer.copy()
            faded.putalpha(layer.getchannel("A").point(lambda a:round(a*weight)))
            replacements[ident] = (box[:2],faded)
        for name in ("upper","lower"):
            replacements[self.parts[name+"Skin"]] = (self.panel[:2],self.warp(opening,name))
        return replacements

    def frame(self, opening):
        return self.composite(self.replacements(opening))

    def guide(self):
        sample = np.linspace(self.group["seamLeft"]-self.x[0],
                             self.group["seamLeft"]-self.x[0]+len(self.group["seamY"])-1,13).round().astype(int)
        points = {}
        lattices = {}
        for side in ("upper","lower"):
            x,y = self.positions(1,side)
            points[side] = [{"rest":[int(self.x[i]),float(self.center[i])],
                             "open":[round(float(x[i]),3),round(float(y[i]),3)]} for i in np.unique(sample)]
            columns = np.unique([0,*sample,len(self.x)-1])
            sx = self.x[columns]
            seam = self.center[columns]
            edge = self.y[0] if side=="upper" else self.y[-1]
            sy = np.linspace(edge+np.zeros_like(seam),seam,5)
            lattice = {}
            for percent in (0,50,100):
                tx, target = self.positions(percent/100,side)
                target = target[columns]
                _,direction,rest_joint,joint = self.vertical_joints(seam,target,side)
                ty = np.where(direction*(sy-rest_joint)<=0,sy-seam+target,
                              edge+(sy-edge)*(joint-edge)/(rest_joint-edge))
                tx = sx+(tx[columns]-sx)*self.horizontal_weight(ty,side)
                lattice[str(percent)] = np.stack((tx,ty),axis=-1).round(3).tolist()
            lattices[side] = lattice
        return {"sourceSha256":self.manifest["sourceSha256"],"importSha256":self.manifest["import"]["sha256"],
                "parts":self.parts,"fixedPanelEdges":self.panel,"positionsInSourcePixels":points,
                "coordinates":{"origin":"top-left","x":"right","y":"down","vertexUnit":"pixel-center",
                               "panelBounds":"left,top inclusive; right,bottom exclusive"},
                "suggestedParameter":{"id":"ParamMouthOpenY","default":0,"valuesByPose":{"0":0,"50":.5,"100":1}},
                "warpMembers":{side:[self.parts[k] for k in roles if k in self.parts]
                               for side,roles in (("upper",("upperSkin","upperRim")),
                                                  ("lower",("lowerSkin","lowerRim","lowerLipMark")))},
                "parentFace":self.group["face"],
                "closedSeamOpacityByParameterValue":({"0":1,"0.12":0,"1":0} if self.covered_seam else {"0":1,"1":1}),
                "localWarpRowsInSourcePixels":lattices,
                "interiorBasis":"inferred from closed mouth ink"}


def export_mouth(directory, destination):
    rig = AssembledMouth(directory)
    if not any(b.get("mouthSkin")==rig.parts["seam"] for b in rig.manifest["bindings"]):
        raise ValueError("Assemble the registered cheek backing before exporting the mouth poses")
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"mouth"
        stage.mkdir()
        for p in (0,25,50,75,100):
            rig.frame(p/100).save(stage/f"opening-{p:03}.png")
        (stage/"guide.json").write_text(json.dumps(rig.guide(),indent=2))
        stage.rename(destination)
    return destination/"guide.json"
