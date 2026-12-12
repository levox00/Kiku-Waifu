"""Registered lower-face and upper-neck form targets for Cubism authoring."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from services.generation.assembled_artwork import AssembledArtwork


class UnsupportedJawSpan(ValueError):
    """The registered area has insufficient connected skin for a local warp."""


def _opaque_depth(column):
    stop = np.flatnonzero(column < 128)
    return int(stop[0]) if stop.size else len(column)


def contact_column(edge, face_top, neck_bottom, backing, weight):
    """Source pixel centres, positive Y down. The ends of both strips stay attached."""
    face_depth = edge - face_top
    neck_depth = neck_bottom - edge - 1
    if min(face_depth, neck_depth, backing) <= 0 or not 0 <= weight <= 1:
        raise ValueError("Invalid jaw attachment bounds")
    # Share the available backing between jaw elevation and shortening of the
    # throat. Bound compression in both tissues by their observed local depth.
    travel = weight * min(backing-1, face_depth / 4, neck_depth / 4)
    jaw_share = face_depth / (face_depth + neck_depth)
    upward = travel * jaw_share
    throat = travel - upward
    descent = weight * min(face_depth, neck_depth) / 4
    following = descent * neck_depth / (neck_depth + face_depth/2)
    # Below neutral the jaw approaches the collar. Its upper neck follows a
    # fraction of that movement; the lowest row retains the torso attachment.
    face = np.array([face_top, edge, neck_bottom], dtype=float)
    neck = np.array([face_top, edge - backing + 1, edge + 1, neck_bottom], dtype=float)
    if neck[1] <= face_top:
        raise ValueError("Insufficient room above the concealed neck")
    return {
        "face": (face, np.array([0., descent, 0.]), np.array([0., -upward, 0.])),
        "neck": (neck, np.array([0., following, following, 0.]), np.array([0., throat, throat, 0.])),
    }


class JawPose(AssembledArtwork):
    def __init__(self, directory):
        super().__init__(directory)
        contact = self.manifest.get("jawContact")
        if not contact:
            raise ValueError("No registered jaw contact in this assembly")
        self.face, self.neck = contact["face"], contact["neck"]
        backing = [b for b in self.manifest["bindings"] if "jawLiftPx" in b
                   and b["movesWith"] == self.neck and b["coverLayers"] == [self.face]]
        if len(backing) != 1:
            raise ValueError("One registered upper-neck backing is required")
        self.backing = backing[0]["id"]
        lift = backing[0]["jawLiftPx"]
        self.planes = {}
        self.anchors = {}
        self.strips = []
        self.roles = {self.face:"face", self.neck:"neck"}
        for binding in self.manifest["bindings"]:
            if binding["movesWith"] in (self.face,self.neck):
                self.roles[binding["id"]] = self.roles[binding["movesWith"]]
        # Additional eye, mouth or hair backing on the same skin shares the
        # local warp wherever its own material intersects the contact strip.
        xmin = min(r["x"] for r in contact["runs"])
        xmax = max(r["x"]+len(r["lastFaceY"]) for r in contact["runs"])
        ymin = min(min(r["lastFaceY"]) for r in contact["runs"])-4*lift
        ymax = self.layers[self.neck][0][3]
        keys = []
        for key in self.roles:
            l,t,r,b = self.layers[key][0]
            if key in (self.face,self.neck,self.backing) or (l<xmax and r>xmin and t<ymax and b>ymin):
                keys.append(key)
        boxes = [self.layers[key][0] for key in keys]
        left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
        self.origin = (left,top)
        size = (max(b[2] for b in boxes)-left, max(b[3] for b in boxes)-top)
        for key in keys:
            box, tile = self.layers[key]
            canvas = Image.new("RGBA", size)
            canvas.paste(tile,(box[0]-left,box[1]-top))
            self.planes[key] = np.array(canvas)
        face, neck, patch = (self.planes[k][:,:,3] for k in (self.face, self.neck, self.backing))
        for run in contact["runs"]:
            edges = run["lastFaceY"]
            columns = []
            for i, edge in enumerate(edges):
                x = run["x"] + i
                row, col = edge-top, x-left
                if not (0 <= col < size[0] and 0 <= row < size[1]-1):
                    raise ValueError("Jaw registration outside the assembled layers")
                if face[row,col] != 255 or neck[row+1,col] != 255 or patch[row,col] != 255:
                    raise ValueError("Jaw registration does not match the assembled layers")
                concealed = _opaque_depth(patch[max(0,row-lift+1):row+1,col][::-1])
                face_depth = min(4*lift, _opaque_depth(face[:row+1,col][::-1])-1)
                neck_depth = _opaque_depth(neck[row+1:,col])-1
                if concealed and face_depth > concealed and neck_depth >= 2:
                    self.anchors[x] = contact_column(edge, edge-face_depth, edge+1+neck_depth,
                                                     concealed, 1)
                    columns.append(x)
            for strip in np.split(columns,np.flatnonzero(np.diff(columns)>1)+1):
                if not len(strip):
                    continue
                start, end = int(strip[0]), int(strip[-1])
                self.strips.append([start,end])
                # Blend into the stationary side of the jaw with zero end slope.
                # Short or interrupted contacts move less instead of making a kink.
                for x in strip:
                    u = min(1., (x-start)/(4*lift), (end-x)/(4*lift))
                    weight = u*u*(3-2*u)
                    for _, down, up in self.anchors[x].values():
                        down *= weight
                        up *= weight
        if not any(grid["face"][2][1] for grid in self.anchors.values()):
            raise UnsupportedJawSpan("No supported moving jaw span")

    def replacements(self, pitch):
        if not np.isfinite(pitch) or not -1 <= pitch <= 1:
            raise ValueError("Normalized pitch must be in [-1, 1]")
        if pitch == 0:
            return {}
        replacements = {}
        for key, base in self.planes.items():
            output = base.copy()
            role = self.roles[key]
            for x, grid in self.anchors.items():
                rest, down, up = grid[role]
                x = x - self.origin[0]
                target = rest + abs(pitch) * (up if pitch > 0 else down)
                y = np.arange(int(rest[0]), int(rest[-1])+1)
                at = np.interp(y, target, rest)
                lower = np.floor(at).astype(int)
                frac = (at-lower)[:,None]
                lo = lower - self.origin[1]
                hi = np.minimum(lo+1, len(base)-1)
                a, b = base[lo,x], base[hi,x]
                alpha_a = (1-frac)*a[:,3:4]
                alpha_b = frac*b[:,3:4]
                alpha = alpha_a+alpha_b
                rgb = (a[:,:3]*alpha_a + b[:,:3]*alpha_b)/np.maximum(alpha,1e-12)
                moved = abs(at-y) > 1e-10
                output[y[moved]-self.origin[1],x] = np.rint(np.column_stack((rgb,alpha))[moved]).astype(np.uint8)
            tile = Image.fromarray(output)
            replacements[key] = (self.origin, tile)
        return replacements

    def frame(self, pitch):
        return self.composite(self.replacements(pitch))

    def guide(self):
        columns = []
        for x, grid in self.anchors.items():
            column = {"x": x}
            for role, (rest, down, up) in grid.items():
                column[role] = {"restY": rest.tolist(), "downY": (rest+down).tolist(),
                                "upY": (rest+up).tolist()}
            columns.append(column)
        return {"format":"apex.local-jaw-forms/v1", "sourceSha256":self.manifest["sourceSha256"], "importSha256":self.manifest["import"]["sha256"],
                "coordinates":"source pixel centres, positive Y down", "size":self.size,
                "parameter":"ParamAngleY", "normalizedKeys":[-1,0,1],
                "layers":{role:[k for k,r in self.roles.items() if r==role] for role in ("face","neck")},
                "columnRunsInclusive":self.strips, "columns":columns,
                "scope":"lower jaw and attached upper neck between observed contacts"}


def export_jaw(directory, destination):
    pose = JawPose(directory)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"jaw"
        stage.mkdir()
        for percent in (-100,-50,0,50,100):
            pose.frame(percent/100).save(stage/f"pitch-{percent:+04}.png")
        (stage/"guide.json").write_text(json.dumps(pose.guide(),indent=2),encoding="utf-8")
        stage.rename(destination)
    return destination/"guide.json"
