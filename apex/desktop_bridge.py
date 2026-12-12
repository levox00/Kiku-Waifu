"""Headless adapter for the Rust desktop app. The existing project reader validates each revision."""

import json
import re
import sys

from packages.runtime.project import open_project
from packages.runtime.render import RigRenderer
from packages.runtime.replay import MotionTimeline, ReplayCursor, capture_replay


def main():
    action, path = sys.argv[1:]
    project = open_project(path)
    if action == "open":
        frames = project.preview_trace["frames"]
        times = [frame["timeMs"] for frame in frames]
        if times != sorted(set(times)) or times[0] != 0 or times[-1] != project.clip["durationMs"]:
            raise ValueError("inconsistent native replay clock")
        if any(not re.fullmatch(r"frames/[0-9]{6}\.png", f["file"]) for f in frames):
            raise ValueError("invalid native replay path")
        roles = {e["layerId"]:e["role"] for e in (project.parts or {}).get("elements", [])}
        result = dict(name=project.rig["id"], revision=project.rig["revisionId"], directory=str(project.directory),
                      duration=times[-1], parameters=project.rig["parameters"],
                      layers=[dict(id=l["id"], name=roles.get(l["id"],l.get("regionId",l["id"]))) for l in project.rig["layers"]],
                      frames=[{k: f[k] for k in ("timeMs", "file", "sha256", "applied")} for f in frames])
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True, allow_nan=False).encode("ascii"))
    elif action in ("pose", "seek", "track"):
        request = json.load(sys.stdin.buffer)
        if project.rig["revisionId"] != request["revision"]:
            raise ValueError("the project revision changed; reopen the model")
        clip = request.get("clip") or project.clip
        layer = request.get("layer")
        if action == "track":
            trace = capture_replay(project.rig, project.assets, clip, request["destination"], fps=25, solo_layer=layer)
            frames = [{k: f[k] for k in ("timeMs","file","sha256","applied")} for f in trace["frames"]]
            sys.stdout.buffer.write(json.dumps(frames, allow_nan=False).encode("ascii"))
            return
        renderer = RigRenderer(project.rig, project.assets)
        if action == "seek":
            timeline = MotionTimeline(clip, project.rig["parameters"], allow_physics=bool(project.rig.get("physicsGroups")))
            _, values = ReplayCursor(renderer, timeline, project.rig).parameters_at(request["timeMs"])
        else:
            values = request["values"]
        frame = renderer.layer_view(values, layer, "solo") if layer is not None else renderer.frame(values)
        if action == "seek":
            metadata = json.dumps(frame.pose.parameters, allow_nan=False).encode("ascii")
            sys.stdout.buffer.write(len(metadata).to_bytes(4, "little") + metadata)
        frame.image.save(sys.stdout.buffer, "PNG")
    else:
        raise ValueError("unknown desktop request")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as error:
        sys.exit(str(error))
