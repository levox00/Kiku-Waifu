"""Sample eyelid travel on an assembled Cubism PSD for an authoring comparison."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from scipy import ndimage
from services.generation.assembled_artwork import AssembledArtwork


_INTERIOR = ("sclera","iris","pupil","highlights")


def _column_curve(values, valid, sigma):
    x = np.arange(len(valid))
    return ndimage.gaussian_filter1d(np.interp(x,x[valid],values[valid]),sigma,mode="nearest")


def _stroke_stretch(centerline, target):
    return np.clip(np.hypot(1,np.gradient(target))/np.hypot(1,np.gradient(centerline)),.65,1.55)


def _lid_shift(image, centerline, target, projection=1.):
    # Interpolate premultiplied samples, keeping transparent edge RGB out of the stroke.
    rgba = np.asarray(image.convert("RGBa"))
    height,width = rgba.shape[:2]
    # A stroke keeps its width normal to the curve. A vertical slice through
    # that stroke becomes wider as the local tangent steepens.
    stretch = _stroke_stretch(centerline,target)*projection
    y = centerline[None,:]+(np.arange(height)[:,None]-target[None,:])/stretch[None,:]
    lo = np.floor(y).astype(int)
    frac = (y-lo)[:,:,None]
    x = np.arange(width)
    first = rgba[lo.clip(0,height-1),x] * ((lo>=0)&(lo<height))[:,:,None]
    second = rgba[(lo+1).clip(0,height-1),x] * ((lo+1>=0)&(lo+1<height))[:,:,None]
    result = np.rint(first*(1-frac)+second*frac).astype(np.uint8)
    return Image.frombytes("RGBa",image.size,result.tobytes()).convert("RGBA")


class EyeClosure:
    def __init__(self, tiles, origin, *, traced_aperture=False, upper_extensions=(), project_lash=False):
        self.tiles = tiles
        self.origin = origin
        self.size = tiles["iris"].size
        self.upper_extensions = tuple(upper_extensions)
        self.project_lash = bool(project_lash and traced_aperture and self.upper_extensions)
        self.extension_curves = {}
        interior = np.maximum.reduce([np.asarray(tiles[k].getchannel("A")) for k in _INTERIOR if k in tiles])
        open_area = interior>=128
        active = open_area.any(axis=0)
        if active.sum()<3:
            raise ValueError("The opening has no measurable horizontal span")
        sigma = max(1.,active.sum()*.012)
        self.top = _column_curve(open_area.argmax(axis=0),active,sigma)
        self.bottom = _column_curve(self.size[1]-open_area[::-1].argmax(axis=0),active,sigma)
        # All original samples, including translucent edges, must fit in the
        # fully open aperture. The first movement should not cut off a fringe.
        ink = interior>0
        columns = np.flatnonzero(ink.any(axis=0))
        axis = np.arange(self.size[0])
        self.open_top = np.minimum(self.top,np.interp(axis,columns,ink.argmax(axis=0)[columns]))
        self.open_bottom = np.maximum(self.bottom,np.interp(axis,columns,self.size[1]-ink[::-1].argmax(axis=0)[columns]))
        upper = np.asarray(tiles["upperLid"].getchannel("A"),dtype=float)
        cols = upper.sum(axis=0)
        if not (cols>0).any():
            raise ValueError("An upper lash is required")
        midline = (upper.cumsum(axis=0)>=cols[None,:]/2).argmax(axis=0)
        self.lid = _column_curve(midline,cols>0,sigma)
        # Both canthi stay joined. Local travel depends on the opening at that column.
        self.active_x = np.flatnonzero(active)
        if self.upper_extensions:
            cols = np.maximum.reduce([cols, *(np.asarray(tiles[role].getchannel("A"),dtype=float).sum(axis=0)
                                              for role in self.upper_extensions)])
        edge = np.flatnonzero(cols>0)
        self.traced_aperture = traced_aperture
        if traced_aperture:
            axis = np.arange(self.size[0])
            # At closure both rims meet within the measured opening. The
            # middle can travel farther than the tapered corners.
            span = max(1.,np.max(self.bottom[active]-self.top[active]))
            local_span = np.clip((self.bottom-self.top)/span,0,1)
            meet = self.top + (.50+.17*local_span)*(self.bottom-self.top)
            self.meet = ndimage.gaussian_filter1d(meet,max(1.,len(self.active_x)*.045))
            # Project the two rims along arcs around the globe. At the start
            # of the sweep part of their travel is toward the camera.
            share = np.clip((self.meet-self.top)/np.maximum(1,self.bottom-self.top),.05,.95)
            self.upper_angle = np.arccos(1-2*share)
            self.lower_angle = np.pi-self.upper_angle
            # A bang can conceal one end of the upper rim in neutral. As it
            # lowers, that end follows the width of the observed aperture.
            self.rest_ends = np.array([edge[0],edge[-1]],dtype=float)
            self.closed_ends = np.array([min(edge[0],self.active_x[0]),max(edge[-1],self.active_x[-1])])
            target_x = np.interp(axis,self.rest_ends,self.closed_ends)
            target = np.interp(target_x,axis,self.meet)
            if self.project_lash:
                # The white can end before the lash does. Continue the observed
                # meeting curve through a short margin rather than flattening it.
                count = max(3,round(len(self.active_x)*.16))
                for side, sample in ((-1,self.active_x[:count]),(1,self.active_x[-count:])):
                    edge = sample[0] if side<0 else sample[-1]
                    slope = np.polyfit(sample,self.meet[sample],1)[0]
                    target += slope*np.clip(side*(target_x-edge),0,count)*side
            self.shift = np.maximum(0,target-self.lid)
            for role in self.upper_extensions:
                alpha = np.asarray(tiles[role].getchannel("A"),dtype=float)
                weight = alpha.sum(axis=0)
                line = (alpha.cumsum(axis=0)>=weight/2).argmax(axis=0)
                center = _column_curve(line,weight>0,sigma)
                self.extension_curves[role] = center,np.maximum(0,target-center)
            return
        width = active.sum()
        stroke = max(1.,float(np.median(cols[active]))/255)
        margin = max(1,min(int(width*.15),round(stroke/2)))
        # Near a canthus the thin visible white disappears under the lash before
        # the ink actually ends. Continue the travel through that interval.
        use = self.active_x[(self.active_x>edge[0]+margin)&(self.active_x<edge[-1]-margin)]
        if len(use)>2*margin+2:
            use = use[margin:-margin]
        axis = np.arange(self.size[0])
        delta = np.interp(axis,[edge[0],*use,edge[-1]],
                          [0,*np.maximum(0,self.bottom[use]-self.lid[use]),0])
        if len(use)>=8:
            # Where a smooth pair of arcs explains the observed rims, carry
            # the lower arc beneath the lash ends. The intersections are the
            # canthi; an outer lash tuft beyond them stays attached.
            upper = np.polynomial.Polynomial.fit(use,self.lid[use],3)
            lower = np.polynomial.Polynomial.fit(use,self.bottom[use],3)
            error = max(np.sqrt(np.mean((upper(use)-self.lid[use])**2)),
                        np.sqrt(np.mean((lower(use)-self.bottom[use])**2)))
            if error<stroke*.25:
                close = lower(axis)-.25*stroke*np.hypot(1,lower.deriv()(axis))
                delta = np.where((axis>=edge[0]) & (axis<=edge[-1]),np.maximum(0,close-upper(axis)),0.)
                self.lid = upper(axis)
        self.shift = ndimage.gaussian_filter1d(delta,sigma)

    def landmarks(self):
        sample = np.unique(np.linspace(self.active_x[0],self.active_x[-1],11).round().astype(int))
        x,y = self.origin
        if self.traced_aperture:
            sample = np.unique(np.linspace(*self.rest_ends,11).round().astype(int))
            targets = np.interp(sample,self.rest_ends,self.closed_ends)
            return [{"x":int(x+i),"closedX":round(float(x+j),3),"openLidY":round(float(y+self.lid[i]),3),
                     "closedLidY":round(float(y+self.lid[i]+self.shift[i]),3),
                     "lowerMarginY":round(float(y+self.bottom[i]),3)} for i,j in zip(sample,targets)]
        return [{"x":int(x+i),"openLidY":round(float(y+self.lid[i]),3),
                 "closedLidY":round(float(y+self.lid[i]+self.shift[i]),3),
                 "lowerMarginY":round(float(y+self.bottom[i]),3)} for i in sample]

    def curves(self, closure):
        if not 0<=closure<=1:
            raise ValueError("Eye closure must be between zero and one")
        upper_phase = lower_phase = closure
        meeting = self.bottom
        if self.traced_aperture:
            upper_phase = (1-np.cos(closure*self.upper_angle))/(1-np.cos(self.upper_angle))
            lower_phase = (1-np.cos(closure*self.lower_angle))/(1-np.cos(self.lower_angle))
            meeting = self.meet
        # Taper the antialiased neutral fringe into the traced margins during
        # the initial travel. At full closure both clipping edges coincide.
        fringe = max(0.,1-closure/.15)
        top = self.top + upper_phase*(meeting-self.top) + fringe*(self.open_top-self.top)
        lower = self.bottom + lower_phase*(meeting-self.bottom)
        bottom = lower + fringe*(self.open_bottom-self.bottom)
        return self.lid+self.shift*upper_phase, lower, top, bottom

    def horizontal_lid_map(self, closure):
        if not self.traced_aperture or self.rest_ends[0]==self.rest_ends[1]:
            return 1.,0.
        left,right = self.rest_ends + closure*(self.closed_ends-self.rest_ends)
        scale = (right-left)/(self.rest_ends[1]-self.rest_ends[0])
        return scale,left-scale*self.rest_ends[0]

    def _upper_curve(self,role,closure,upper):
        if role not in self.extension_curves:
            return self.lid,upper
        center,travel = self.extension_curves[role]
        phase = closure
        if self.traced_aperture:
            phase = (1-np.cos(closure*self.upper_angle))/(1-np.cos(self.upper_angle))
        return center,center+travel*phase

    def bind_paired_lash_bridge(self, donor, roles):
        """Recover local lid travel from the other, unoccluded eye of this image."""
        iris = np.nonzero(np.asarray(self.tiles["iris"].getchannel("A"))>=128)[1]
        other = np.nonzero(np.asarray(donor.tiles["iris"].getchannel("A"))>=128)[1]
        if min(iris.size,other.size)<32:
            return
        scale = (np.ptp(np.percentile(iris,[2,98]))+1)/(np.ptp(np.percentile(other,[2,98]))+1)
        if not .72<=scale<=1.4:
            return
        columns = np.arange(self.size[0])
        reflected = np.median(other)-(columns-np.median(iris))/scale
        travel = np.interp(reflected,np.arange(donor.size[0]),donor.shift)*scale
        sigma = max(1.,self.active_x.size*.012)
        for role in roles:
            alpha = np.asarray(self.tiles[role].getchannel("A"))
            mass = alpha.sum(axis=0)
            center = (alpha.cumsum(axis=0)>=mass[None,:]/2).argmax(axis=0)
            self.extension_curves[role] = _column_curve(center,mass>0,sigma),travel

    def lid_vertices(self, role, points, closure):
        """Forward-map PSD pixel-edge coordinates, leaving texture coordinates at rest."""
        upper,lower,_,_ = self.curves(closure)
        is_upper = role=="upperLid" or role in self.upper_extensions
        if not is_upper and role!="lowerLid":
            raise ValueError("A lid layer is required")
        center,target = self._upper_curve(role,closure,upper) if is_upper else (self.bottom,lower)
        x,y = (np.asarray(points,dtype=float)-self.origin).T
        axis = np.arange(self.size[0])
        stretch = _stroke_stretch(center,target)
        # Interpolate the affine coefficients of neighboring pixel columns.
        yy = y*np.interp(x-.5,axis,stretch) + np.interp(x-.5,axis,target+.5-(center+.5)*stretch)
        if is_upper:
            if self.project_lash:
                middle = np.interp(x-.5,axis,target)+.5
                yy = middle+(yy-middle)*np.interp(x-.5,axis,self._lash_projection(closure))
            scale,offset = self.horizontal_lid_map(closure)
            x = x*scale+offset
        return np.column_stack((x,yy))+self.origin

    def _lash_projection(self, closure):
        # A rotating lid presents a narrower stroke to the camera as it closes.
        return np.cos(.5*closure*self.upper_angle)

    def pose(self, closure, *, project_width=True):
        upper,lower,top,bottom = self.curves(closure)
        if not closure:
            return self.tiles
        yy = np.arange(self.size[1])[:,None]
        coverage = np.clip(np.minimum(yy+1,bottom)-np.maximum(yy,top),0,1)
        result = {}
        for role,tile in self.tiles.items():
            if role=="upperLid" or role in self.upper_extensions:
                center,target = self._upper_curve(role,closure,upper)
                projection = self._lash_projection(closure) if self.project_lash and project_width else 1.
                result[role] = _lid_shift(tile,center,target,projection)
                scale,offset = self.horizontal_lid_map(closure)
                if scale!=1 or offset!=0:
                    result[role] = result[role].transform(self.size,Image.Transform.AFFINE,
                        (1/scale,0,-offset/scale,0,1,0),Image.Resampling.BILINEAR)
            else:
                if role=="lowerLid" and self.traced_aperture:
                    tile = _lid_shift(tile,self.bottom,lower)
                alpha = np.asarray(tile.getchannel("A"))
                weight = coverage if role in _INTERIOR else min(1., (1-closure)/.15)
                clipped = tile.copy()
                clipped.putalpha(Image.fromarray(np.rint(weight*alpha).astype(np.uint8)))
                result[role] = clipped
        return result


def registered_eye(layers, parts, canvas, basis, extensions=(), *, project_lash=False):
    bounds = [layers[k][0] for k in parts.values()]
    pad = max(4,round(.12*(max(b[2] for b in bounds)-min(b[0] for b in bounds))))
    left = max(0,min(b[0] for b in bounds)-pad)
    top = max(0,min(b[1] for b in bounds)-pad)
    right = min(canvas[0],max(b[2] for b in bounds)+pad)
    bottom = min(canvas[1],max(b[3] for b in bounds)+pad)
    fields = {}
    for role,key in parts.items():
        box,tile = layers[key]
        plane = Image.new("RGBA",(right-left,bottom-top))
        plane.paste(tile,(box[0]-left,box[1]-top))
        fields[role] = plane
    return EyeClosure(fields,(left,top),traced_aperture=basis=="registered-aperture-and-visible-lash",
                      upper_extensions=extensions,project_lash=project_lash)


class AssembledEyes(AssembledArtwork):
    def __init__(self, directory, *, baseline_groups=None):
        super().__init__(directory)
        groups = self.manifest.get("eyeGroups",{}) if baseline_groups is None else baseline_groups
        self.eyes = {}
        self.ids = {}
        bridges = {}
        for side,group in groups.items():
            parts = dict(group["parts"])
            extensions = {}
            project_lash = False
            for binding in self.manifest.get("bindings",[]):
                if binding["movesWith"]==parts["upperLid"]:
                    role = "upperLidExtension/"+binding["id"]
                    extensions[role] = binding["id"]
                    project_lash |= binding.get("projectLash") is True
                    if binding.get("lashBridge") is True and group.get("basis")=="paired-visible-pigments":
                        bridges.setdefault(side,[]).append(role)
            parts.update(extensions)
            self.eyes[side] = registered_eye(self.layers,parts,self.size,group.get("basis"),extensions,
                                            project_lash=project_lash)
            self.ids[side] = parts
        for side,roles in bridges.items():
            other = "r" if side=="l" else "l"
            if other in self.eyes and not self.eyes[other].upper_extensions:
                self.eyes[side].bind_paired_lash_bridge(self.eyes[other],roles)

    def replacements(self, closures):
        replacements = {}
        for side,closure in closures.items():
            if side not in self.eyes:
                raise ValueError(f"No measured eye parts for side {side}")
            eye = self.eyes[side]
            for role,tile in eye.pose(closure).items():
                replacements[self.ids[side][role]] = (eye.origin,tile)
        return replacements

    def frame(self, closures):
        return self.composite(self.replacements(closures))


def export_blink(directory, side, destination):
    from services.generation.eye_keyforms import EyeKeyformPlayback,eye_keyforms
    rig = AssembledEyes(directory)
    sides = ("l","r") if side=="both" else (side,)
    marked = {b["blinkLid"] for b in rig.manifest["bindings"] if "blinkLid" in b}
    if any(s not in rig.eyes or rig.ids[s]["upperLid"] not in marked for s in sides):
        raise ValueError("Prepare skin under the requested eye and assemble it before exporting the blink")
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"blink"
        stage.mkdir()
        geometry = eye_keyforms(rig,sides)
        player = EyeKeyformPlayback(rig,geometry)
        for percent in (0,25,50,75,100):
            player.frame({s:1-percent/100 for s in sides}).save(stage/f"closure-{percent:03}.png")
        guide = {s:{"parts":rig.ids[s],"lidPositionsInSourcePixels":rig.eyes[s].landmarks()} for s in sides}
        (stage/"keyforms.json").write_text(json.dumps(geometry,separators=(",",":")),encoding="utf-8")
        (stage/"guide.json").write_text(json.dumps({"sourceSha256":rig.manifest["sourceSha256"],
                                                  "importSha256":rig.manifest["import"]["sha256"],"eyes":guide,
                                                  "keyforms":"keyforms.json"},indent=2))
        stage.rename(destination)
    return destination/"guide.json"
