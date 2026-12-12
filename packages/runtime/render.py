"""Deterministic CPU rasterizer for the same textured meshes used by APEX."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

import numpy as np
from PIL import Image, ImageChops

from packages.runtime.pose import MeshPose, PoseEvaluator, PoseFrame


def _read_png(binding, assets, size, modes):
    ident = binding["assetId"]
    png = assets.get(ident)
    if not isinstance(png, bytes) or sha256(png).hexdigest() != binding["sha256"]:
        raise ValueError(f"missing PNG or SHA-256 mismatch for {ident!r}")
    with Image.open(BytesIO(png)) as image:
        if image.format != "PNG" or image.size != size or image.mode not in modes or image.n_frames != 1:
            raise ValueError(f"expected a single {size} {modes} PNG for {ident!r}")
        return image.copy()


def read_layer(layer, assets):
    """Decode an RGBA texture and multiply a separately bound grayscale mask if present."""
    bounds = layer["bounds"]
    size = bounds["width"], bounds["height"]
    rgba = _read_png(layer["rgba"], assets, size, ("RGBA",))
    if "mask" in layer:
        mask = _read_png(layer["mask"], assets, size, ("L", "1")).convert("L")
        rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), mask))
    return rgba


def _linear_texels(texture, x, y):
    """Interpolate premultiplied samples across a cropped layer's transparent border."""
    i,j = np.floor(x).astype(int),np.floor(y).astype(int)
    u,v = x-i,y-j
    result = np.zeros((len(x),4))
    for dx,wx in ((0,1-u),(1,u)):
        for dy,wy in ((0,1-v),(1,v)):
            xx,yy = i+dx,j+dy
            valid = (xx>=0)&(xx<texture.shape[1])&(yy>=0)&(yy<texture.shape[0])
            sample = texture[yy[valid],xx[valid]]
            alpha = sample[:,3]*wx[valid]*wy[valid]
            result[valid,:3] += sample[:,:3]*alpha[:,None]
            result[valid,3] += alpha
    alpha = result[:,3:]
    np.divide(result[:,:3],alpha,out=result[:,:3],where=alpha>0)
    result = np.rint(result).clip(0,255).astype(np.uint8)
    result[result[:,3]==0,:3] = 0
    return result


def _raster_mesh(mesh, state, texture, width, height, sampling, texels=None, *, linear=False):
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    if state.opacity == 0 and texels is None:
        return rgba
    vertices = state.vertices
    uv, sample_width, sample_height, offset_x, offset_y = sampling
    tex_height, tex_width = texture.shape[:2]
    for triangle in mesh["triangles"]:
        points = vertices[triangle]
        left, top = np.maximum(0, np.floor(points.min(axis=0)).astype(int))
        right, bottom = np.minimum([width, height], np.ceil(points.max(axis=0)).astype(int))
        if left >= right or top >= bottom:
            continue
        a, b, c = points
        bx, by = b - a
        cx, cy = c - a
        area = bx * cy - by * cx
        if abs(area) <= 1e-12:
            continue
        ys, xs = np.ogrid[top:bottom, left:right]
        px, py = xs + 0.5 - a[0], ys + 0.5 - a[1]
        u = (px * cy - py * cx) / area
        v = (bx * py - by * px) / area
        inside = (u >= -1e-10) & (v >= -1e-10) & (u + v <= 1 + 1e-10)
        uv_a, uv_b, uv_c = uv[triangle]
        sampled_uv = uv_a + u[inside, None] * (uv_b - uv_a) + v[inside, None] * (uv_c - uv_a)
        tu, tv = sampled_uv.T
        tx = np.clip((tu * sample_width).astype(int) - offset_x, 0, tex_width - 1)
        ty = np.clip((tv * sample_height).astype(int) - offset_y, 0, tex_height - 1)
        if linear:
            samples = _linear_texels(texture,tu*sample_width-offset_x-.5,tv*sample_height-offset_y-.5)
        else:
            samples = texture[ty,tx]
        rgba[top:bottom, left:right][inside] = samples
        if texels is not None:
            texels[top:bottom, left:right][inside] = ty * tex_width + tx
    rgba[:, :, 3] = np.rint(rgba[:, :, 3] * state.opacity).astype(np.uint8)
    return rgba


def render_layer_mesh(mesh, state, layer, origin, size):
    """Sample a posed ArtMesh against its original registered PSD layer."""
    state = MeshPose(state.vertices-origin,state.opacity)
    sampling = np.asarray(mesh["uvs"]),layer.width,layer.height,0,0
    return Image.fromarray(_raster_mesh(mesh,state,np.asarray(layer),*size,sampling,linear=True))


@dataclass(frozen=True)
class RenderedFrame:
    image: Image.Image
    pose: PoseFrame


class RigRenderer:
    """Sample a fixed rig revision with verified, decoded textures."""

    def __init__(self, rig, assets):
        self._evaluator = PoseEvaluator(rig)
        self.size = rig["canvas"]["width"], rig["canvas"]["height"]
        self._layers = {layer["id"]: np.asarray(read_layer(layer, assets)) for layer in rig["layers"]}
        self._meshes = deepcopy({mesh["id"]: mesh for mesh in rig["meshes"]})
        layers = {layer["id"]: layer for layer in rig["layers"]}
        self._sampling = {}
        for ident, mesh in self._meshes.items():
            layer = layers[mesh["layerId"]]
            bounds = layer["bounds"]
            outer = layer.get("uncroppedBounds", bounds)
            dx, dy = bounds["x"] - outer["x"], bounds["y"] - outer["y"]
            uv = np.asarray(mesh["uvs"])
            if "uncroppedBounds" in layer:
                # Interpolate and choose texels in the same frame as the original raster.
                uv = (uv * [bounds["width"], bounds["height"]] + [dx, dy]) / [outer["width"], outer["height"]]
            self._sampling[ident] = uv, outer["width"], outer["height"], dx, dy
        self._draw_order = sorted(self._meshes, key=lambda ident: self._meshes[ident]["drawOrder"])
        self._mask_ids = {mask for mesh in self._meshes.values() for mask in mesh.get("maskMeshIds", [])}

    def _planes(self, pose, *, front_first=False, sample_ids=False, draw_order=None):
        masks = {}

        def texture(ident, state, texels=None):
            mesh = self._meshes[ident]
            return _raster_mesh(mesh, state, self._layers[mesh["layerId"]], *self.size,
                                self._sampling[ident], texels)

        def source_alpha(ident):
            if ident not in masks:
                # Cubism samples the posed texture even when the source itself is faded or clipped.
                full = MeshPose(pose.meshes[ident].vertices, 1)
                masks[ident] = texture(ident, full)[:, :, 3].copy()
            return masks[ident]

        def raster(ident, texels=None):
            state = pose.meshes[ident]
            if ident in self._mask_ids and ident not in masks:
                pixels = texture(ident, MeshPose(state.vertices, 1), texels)
                masks[ident] = pixels[:, :, 3].copy()
                if state.opacity != 1:
                    pixels[:, :, 3] = np.rint(masks[ident] * state.opacity).astype(np.uint8)
            else:
                pixels = texture(ident, state, texels)
            if clipping_ids := self._meshes[ident].get("maskMeshIds"):
                coverage = source_alpha(clipping_ids[0])
                for other in clipping_ids[1:]:
                    remaining = (255 - coverage).astype(np.uint16) * (255 - source_alpha(other))
                    coverage = 255 - ((remaining + 127) // 255)
                pixels[:, :, 3] = (pixels[:, :, 3].astype(np.uint16) * coverage + 127) // 255
            return pixels

        order = self._draw_order if draw_order is None else draw_order
        for ident in reversed(order) if front_first else order:
            texels = np.full(self.size[::-1], -1, dtype=np.int32) if sample_ids else None
            yield ident, Image.fromarray(raster(ident, texels)), texels

    def neutral_samples(self):
        """Yield front-first planes with actual crop-local sample addresses (-1 outside each mesh)."""
        yield from self._planes(self._evaluator.evaluate({}), front_first=True, sample_ids=True)

    def neutral_planes(self, *, front_first=False):
        """Yield clipped native neutral planes, optionally starting at the front."""
        for ident, plane, _ in self._planes(self._evaluator.evaluate({}), front_first=front_first):
            yield ident, plane

    def posed_planes(self, values, *, front_first=False):
        """Registered, clipped planes before alpha composition at a requested pose."""
        for ident, plane, _ in self._planes(self._evaluator.evaluate(values), front_first=front_first):
            yield ident, plane

    def frame(self, values=None):
        """Render one frame and return the exact applied pose used for compositing."""
        pose = self._evaluator.evaluate(values)
        frame = Image.new("RGBA", self.size)
        for _, plane, _ in self._planes(pose):
            frame.alpha_composite(plane)
        return RenderedFrame(frame, pose)

    def layer_view(self, values, layer_id, mode):
        """Inspect one native layer with the same pose, masks and draw order as the model."""
        if layer_id not in self._layers or mode not in ("solo", "overlay", "visible", "hide"):
            raise ValueError("unknown layer or inspection mode")
        pose = self._evaluator.evaluate(values)
        if mode == "visible":
            # Back-to-front compositing of selected alpha, attenuated by every later mesh.
            weight = np.zeros(self.size[::-1], dtype=np.float64)
            for ident, plane, _ in self._planes(pose):
                alpha = np.asarray(plane.getchannel("A"), dtype=np.float64) / 255
                weight *= 1 - alpha
                if self._meshes[ident]["layerId"] == layer_id:
                    weight += alpha
            image = Image.fromarray(np.rint(weight.clip(0, 1)*255).astype("uint8")).convert("RGBA")
            return RenderedFrame(image, pose)
        order = self._draw_order
        if mode in ("solo", "hide"):
            order = [m for m in order if (self._meshes[m]["layerId"] == layer_id) == (mode == "solo")]
        frame = Image.new("RGBA", self.size)
        for ident, plane, _ in self._planes(pose, draw_order=order):
            if mode == "overlay" and self._meshes[ident]["layerId"] == layer_id:
                alpha = plane.getchannel("A")
                plane = Image.blend(plane, Image.new("RGBA", self.size, "#ffae25"), .7)
                plane.putalpha(alpha)
            frame.alpha_composite(plane)
        return RenderedFrame(frame, pose)

    def pick_layer(self, values, x, y):
        """Return the largest visible alpha contributor at a rig pixel. Break ties front-first."""
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            return None
        contributions = {}
        transmission = 1.
        pose = self._evaluator.evaluate(values)
        for ident, plane, _ in self._planes(pose, front_first=True):
            alpha = plane.getpixel((x, y))[3] / 255
            if alpha:
                layer = self._meshes[ident]["layerId"]
                contributions[layer] = contributions.get(layer, 0.) + transmission * alpha
                transmission *= 1 - alpha
                if not transmission:
                    break
        return max(contributions, key=contributions.get) if contributions else None


def render_frame(rig, assets, values=None):
    """Sample, texture and composite one pose."""
    return RigRenderer(rig, assets).frame(values).image
