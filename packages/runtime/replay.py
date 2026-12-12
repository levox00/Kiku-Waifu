"""Replay MotionClip v1 on the native RigIR renderer and capture synchronized PNGs."""

import json
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from packages.runtime.render import RenderedFrame, RigRenderer
from packages.runtime.physics import PHYSICS_FPS, PhysicsStepper
from packages.schemas import validate


@dataclass(frozen=True)
class ReplayFrame:
    time_ms: int
    requested: dict[str, float]
    rendered: RenderedFrame


class MotionTimeline:
    """Linear sparse tracks. Before a delayed first key, interpolate from rig default at t=0."""

    def __init__(self, clip, parameters, bindings=None, *, allow_physics=False):
        validate(clip, expected_kind="MotionClip")
        initial = clip["initialState"]
        if (initial["physicsEnabled"] or initial["warmupMs"]) and not (initial["physicsEnabled"] and allow_physics):
            raise ValueError("this playback path does not support physics or warmup without an enabled physics rig")
        self.physics_enabled = initial["physicsEnabled"]
        self.warmup_ms = initial["warmupMs"]
        self.duration_ms = clip["durationMs"]
        bindings = {} if bindings is None else bindings
        parameter_by_id = {parameter["id"]: parameter for parameter in parameters}
        self._tracks = {}
        owners = {}
        for sample in clip["samples"]:
            if sample.get("triggers"):
                raise ValueError("the native replay does not yet support triggers")
            time = sample["timeMs"]
            for control, value in sample["inputs"].items():
                ident = bindings.get(control, control)
                if ident not in parameter_by_id:
                    raise ValueError(f"unbound motion input {control!r}: {ident!r}")
                if owners.setdefault(ident, control) != control:
                    raise ValueError(f"multiple motion inputs bound to {ident!r}")
                parameter = parameter_by_id[ident]
                if not parameter["minimum"] <= value <= parameter["maximum"]:
                    raise ValueError(f"motion input {control!r} is outside the range of {ident!r}")
                if ident not in self._tracks:
                    self._tracks[ident] = [(0, parameter["default"])] if time else []
                self._tracks[ident].append((time, value))
        self.bindings = {control: ident for ident, control in owners.items()}

    def linear_tracks(self):
        """Yield native parameter IDs and immutable keys, explicitly holding to the endpoint."""
        for ident, keys in self._tracks.items():
            points = tuple(keys)
            if points[-1][0] < self.duration_ms:
                points += ((self.duration_ms, points[-1][1]),)
            yield ident, points

    def at(self, time_ms):
        if type(time_ms) is not int or not 0 <= time_ms <= self.duration_ms:
            raise ValueError("motion timestamp must be an integer within the clip")
        return self.sample(time_ms)

    def sample(self, time_ms):
        """Sample within clip bounds, including fractional milliseconds on the solver clock."""
        if not 0 <= time_ms <= self.duration_ms:
            raise ValueError("motion timestamp must be within the clip")
        pose = {}
        for ident, keys in self._tracks.items():
            index = bisect_right(keys, time_ms, key=lambda pair: pair[0])
            left_time, left_value = keys[index - 1]
            if index == len(keys) or time_ms == left_time:
                pose[ident] = left_value
            else:
                right_time, right_value = keys[index]
                fraction = (time_ms - left_time) / (right_time - left_time)
                pose[ident] = left_value + (right_value - left_value) * fraction
        return pose


def _time_grid(duration, fps):
    if type(fps) is not int or not 1 <= fps <= 1000:
        raise ValueError("FPS must be an integer between 1 and 1000 for millisecond timestamps")
    intervals = (duration * fps + 999) // 1000
    for index in range(intervals):
        yield index * 1000 // fps
    yield duration


class ReplayCursor:
    """Evaluate native clip time on demand, rebuilding particle history on backward seeks."""

    def __init__(self, renderer, timeline, rig):
        self.renderer = renderer
        self.timeline = timeline
        self.rig = rig
        self.physics = PhysicsStepper(rig) if timeline.physics_enabled else None
        self.step = 0
        self.initial = timeline.at(0)

    def parameters_at(self, time):
        requested = self.timeline.at(time)
        applied = requested
        if self.physics:
            whole, fraction = divmod((time + self.timeline.warmup_ms) * PHYSICS_FPS, 1000)
            if whole < self.step:
                self.physics = PhysicsStepper(self.rig)
                self.step = 0
            while self.step < whole:
                self.step += 1
                sample_time = self.step * 1000 / PHYSICS_FPS - self.timeline.warmup_ms
                self.physics.step(self.initial if sample_time <= 0 else self.timeline.sample(sample_time))
            applied = requested | self.physics.interpolate(fraction / 1000)
        return requested, applied

    def frame_at(self, time):
        requested, applied = self.parameters_at(time)
        return ReplayFrame(time, requested, self.renderer.frame(applied))


def _frames(renderer, timeline, fps, rig, solo_layer=None):
    cursor = ReplayCursor(renderer, timeline, rig)
    for time in _time_grid(timeline.duration_ms, fps):
        if solo_layer is None:
            yield cursor.frame_at(time)
        else:
            requested, applied = cursor.parameters_at(time)
            yield ReplayFrame(time, requested, renderer.layer_view(applied, solo_layer, "solo"))


def replay_frames(rig, assets, clip, *, fps, bindings=None):
    """Yield frames on the requested virtual clock, including the exact end timestamp."""
    renderer = RigRenderer(rig, assets)
    timeline = MotionTimeline(clip, rig["parameters"], bindings, allow_physics=bool(rig.get("physicsGroups")))
    yield from _frames(renderer, timeline, fps, rig)


def _json_bytes(document):
    return (json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def capture_replay(rig, assets, clip, destination, *, fps, bindings=None, solo_layer=None, check_cancel=None):
    """Write a new immutable PNG/trace bundle and publish only a completed capture."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    renderer = RigRenderer(rig, assets)
    timeline = MotionTimeline(clip, rig["parameters"], bindings, allow_physics=bool(rig.get("physicsGroups")))
    trace = {
        "schemaVersion": 1, "renderer": "apex-rigir-cpu-v1",
        "rig": {"id": rig["id"], "revisionId": rig["revisionId"], "sha256": sha256(_json_bytes(rig)).hexdigest()},
        "clip": {"id": clip["id"], "seed": clip["seed"], "sha256": sha256(_json_bytes(clip)).hexdigest(),
                 "durationMs": timeline.duration_ms, "initialState": clip["initialState"].copy()},
        "clock": {"fps": fps, "timestampUnit": "ms", "endpointIncluded": True},
        "canvas": {"width": renderer.size[0], "height": renderer.size[1], "pixelFormat": "RGBA8"},
        "bindings": timeline.bindings, "frames": [],
    }
    with TemporaryDirectory(prefix=".apex-capture-", dir=destination.parent) as temp:
        capture = Path(temp) / "capture"
        frames = capture / "frames"
        frames.mkdir(parents=True)
        if timeline.physics_enabled:
            trace["clock"]["physicsFps"] = PHYSICS_FPS
        if solo_layer is not None:
            trace["soloLayer"] = solo_layer
        for index, frame in enumerate(_frames(renderer, timeline, fps, rig, solo_layer)):
            if check_cancel is not None:
                check_cancel()
            path = frames / f"{index:06d}.png"
            frame.rendered.image.save(path, format="PNG")
            trace["frames"].append({
                "timeMs": frame.time_ms, "file": f"frames/{path.name}",
                "sha256": sha256(path.read_bytes()).hexdigest(),
                "requested": frame.requested, "applied": frame.rendered.pose.parameters,
                "opacity": {ident: mesh.opacity for ident, mesh in frame.rendered.pose.meshes.items()},
            })
        (capture / "trace.json").write_bytes(_json_bytes(trace))
        capture.rename(destination.absolute())
    return trace
