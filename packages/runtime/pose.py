"""Evaluate one frame from the shared RigIR in canvas pixel coordinates."""

from bisect import bisect_right
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from math import isfinite, prod

import numpy as np

from packages.schemas import validate


@dataclass(frozen=True)
class MeshPose:
    vertices: np.ndarray
    opacity: float


@dataclass(frozen=True)
class PoseFrame:
    parameters: dict[str, float]
    meshes: dict[str, MeshPose]


def _tracks(keyforms, target):
    tracks = defaultdict(lambda: defaultdict(list))
    joint = defaultdict(lambda: defaultdict(dict))
    for key in keyforms:
        coordinates = key["coordinates"]
        if len(coordinates) != 1:
            axes = tuple(sorted(coordinates))
            joint[key[target]][axes][tuple(coordinates[a] for a in axes)] = (
                np.asarray(key["positions"]), key.get("opacity"))
            continue
        (parameter, value), = coordinates.items()
        tracks[key[target]][parameter].append((value, np.asarray(key["positions"]), key.get("opacity")))
    for parameters in tracks.values():
        for track in parameters.values():
            track.sort(key=lambda entry: entry[0])
    for ident, groups in joint.items():
        used = set(tracks[ident])
        for axes, cells in groups.items():
            if used.intersection(axes):
                raise ValueError(f"{ident} repeats an axis in multiple absolute keyform tracks")
            used.update(axes)
            levels = [sorted({cell[i] for cell in cells}) for i in range(len(axes))]
            if len(cells) != prod(map(len, levels)) or any(len(v)<2 for v in levels):
                raise ValueError(f"{ident} has an incomplete multi-parameter keyform grid")
            tracks[ident][axes] = (levels, cells)
    return tracks


def _weighted_forms(tracks, values):
    for axes, track in tracks.items():
        if isinstance(axes, str):
            left,right,t = _sample(track,values[axes])
            yield left[1],left[2],1-t
            if t:
                yield right[1],right[2],t
            continue
        levels,cells = track
        brackets = []
        for axis,keys in zip(axes,levels):
            value = values[axis]
            i = bisect_right(keys,value)
            if i==0 or i==len(keys) or value==keys[i-1]:
                brackets.append([(keys[max(0,i-1)],1.)])
            else:
                u=(value-keys[i-1])/(keys[i]-keys[i-1])
                brackets.append([(keys[i-1],1-u),(keys[i],u)])
        for corner in product(*brackets):
            coords,weights=zip(*corner)
            positions,alpha=cells[coords]
            yield positions,alpha,prod(weights)


def _sample(track, value):
    index = bisect_right(track, value, key=lambda entry: entry[0])
    if index == 0:
        return track[0], track[0], 0
    if index == len(track):
        return track[-1], track[-1], 0
    left = track[index - 1]
    right = track[index]
    return left, right, (value - left[0]) / (right[0] - left[0])


def _warp_basis(grid):
    rows, columns = grid["rows"], grid["columns"]
    points = np.reshape(grid["points"], (rows, columns, 2))
    origin = points[0, 0]
    extent = points[-1, -1] - origin
    x = np.linspace(origin[0], points[-1, -1, 0], columns)
    y = np.linspace(origin[1], points[-1, -1, 1], rows)
    if (np.any(extent == 0) or not np.allclose(points[:, :, 0], x, rtol=0, atol=1e-8)
            or not np.allclose(points[:, :, 1], y[:, None], rtol=0, atol=1e-8)):
        raise ValueError("the pose evaluator requires a regular rectangular neutral warp lattice")
    return origin, extent, np.array([columns - 1, rows - 1])


def _warp(vertices, basis, displacement):
    origin, extent, steps = basis
    locations = np.clip((vertices - origin) / extent, 0, 1) * steps
    left, top = np.minimum(locations.astype(int), steps - 1).T
    u, v = (locations - np.column_stack((left, top))).T
    delta = displacement.reshape(steps[1] + 1, steps[0] + 1, 2)
    upper = delta[top, left] * (1 - u[:, None]) + delta[top, left + 1] * u[:, None]
    lower = delta[top + 1, left] * (1 - u[:, None]) + delta[top + 1, left + 1] * u[:, None]
    return vertices + upper * (1 - v[:, None]) + lower * v[:, None]


class PoseEvaluator:
    """Validate and prepare a rig revision once for repeated sampling."""

    def __init__(self, rig):
        validate(rig, expected_kind="RigIR")
        self._parameters = deepcopy({parameter["id"]: parameter for parameter in rig["parameters"]})
        self._mesh_tracks = _tracks(rig["keyforms"], "meshId")
        self._deformer_tracks = _tracks(rig.get("deformerKeyforms", []), "deformerId")
        deformers = {node["id"]: node for node in rig["deformers"]}
        self._deformer_rest, self._warp_bases, self._meshes = {}, {}, {}

        def parent_chain(ident):
            parents = []
            while ident is not None:
                if ident in self._deformer_tracks:
                    parents.append(ident)
                ident = deformers[ident].get("parentId")
            return parents

        self._baked_warp_parents = {}
        for ident in self._deformer_tracks:
            node = deformers[ident]
            grid = node.get("grid")
            self._deformer_rest[ident] = np.asarray(grid["points"] if grid else [node["pivot"]], dtype=float)
            if grid:
                self._warp_bases[ident] = _warp_basis(grid)
                if node.get("bakeParentWarp"):
                    self._baked_warp_parents[ident] = parent_chain(node.get("parentId"))
        self._coincident_warps = {ident for ident, parents in self._baked_warp_parents.items()
                                  if parents and np.array_equal(self._deformer_rest[ident], self._deformer_rest[parents[0]])}
        for mesh in rig["meshes"]:
            self._meshes[mesh["id"]] = (np.asarray(mesh["vertices"], dtype=float), mesh.get("opacity", 1),
                                       parent_chain(mesh.get("deformerId")))

    def evaluate(self, values=None):
        """Interpolate parameter tracks and compose mesh motion with its deformer chain."""
        values = {} if values is None else values
        if unexpected := set(values) - self._parameters.keys():
            raise ValueError(f"unknown pose parameters: {', '.join(sorted(unexpected))}")
        pose_values = {}
        for ident, parameter in self._parameters.items():
            value = values.get(ident, parameter["default"])
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError(f"parameter {ident!r} must be a finite number")
            pose_values[ident] = min(parameter["maximum"], max(parameter["minimum"], value))

        displacements = {}
        for ident, tracks in self._deformer_tracks.items():
            rest = self._deformer_rest[ident]
            delta = np.zeros_like(rest)
            for positions, _, weight in _weighted_forms(tracks,pose_values):
                delta += (positions-rest)*weight
            displacements[ident] = delta

        baked = {}

        def apply_chain(points, parents):
            for ident in parents:
                delta = displacements[ident]
                basis = self._warp_bases.get(ident)
                if ident in self._baked_warp_parents:
                    if ident in self._coincident_warps and not np.any(delta):
                        continue
                    if ident not in baked:
                        rest = self._deformer_rest[ident]
                        baked[ident] = apply_chain(rest + delta, self._baked_warp_parents[ident]) - rest
                    return _warp(points, basis, baked[ident])
                points = _warp(points, basis, delta) if basis is not None else points + delta[0]
            return points

        posed = {}
        for ident, (rest, base, parents) in self._meshes.items():
            vertices, opacity = rest.copy(), base
            for positions, alpha, weight in _weighted_forms(self._mesh_tracks.get(ident, {}),pose_values):
                vertices += (positions-rest)*weight
                if alpha is not None:
                    opacity += (alpha-base)*weight
            posed[ident] = MeshPose(apply_chain(vertices, parents), min(1.0, max(0.0, opacity)))
        return PoseFrame(pose_values, posed)


def evaluate_pose(rig, values=None):
    """Sample one pose from a RigIR document."""
    return PoseEvaluator(rig).evaluate(values).meshes
