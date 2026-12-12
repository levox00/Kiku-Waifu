"""Material chains shared by native playback and the development Cubism exporter."""

from cmath import phase, rect
from math import dist, exp, radians


PHYSICS_FPS = 60


def material_chains(rig):
    parameters = {p["id"]: p for p in rig["parameters"]}
    chains = []
    for group in rig.get("physicsGroups", []):
        material = group.get("pendulum")
        if material:
            length = 12 * material["length"]
            mass = material["mass"]
            compliance = min(1., .4 + .4 * mass)
            mobility = exp(-material["drag"])
            acceleration = min(2., 1.5 / mass)
            fractions = (.5, .5) if material["model"] == "spring_pendulum" else (1.,)
            segments = [(length * f, mobility, compliance, acceleration) for f in fractions]
        else:
            points = group["particles"]
            segments = [(dist(a["position"], b["position"]), b["mobility"], 1 - .9*b["damping"], 1.)
                        for a,b in zip(points, points[1:])]
            if any(length <= 0 for length, *_ in segments):
                raise ValueError(f"{group['id']} contains a zero-length segment")
        inputs = []
        norm = max(1., *(abs(w) for w in group["inputs"].values()))
        for axis, weight in group["inputs"].items():
            if axis.endswith("Z") or (material and axis == material["pitchDriverId"]):
                source = "ANGLE"
            elif axis.endswith("Y"):
                source = "Y"
            else:
                source = "X"
            inputs.append(dict(axis=axis, source=source, gain=.6*weight/norm))
        outputs = []
        for axis, weight in group["outputs"].items():
            p = parameters[axis]
            outputs.append(dict(axis=axis, scale=weight*(p["maximum"]-p["minimum"])/2))
        chains.append(dict(id=group["id"], inputs=inputs, outputs=outputs, normalization=10.*norm,
                           segments=segments, gravity=material["gravity"] if material else [0,-1],
                           wind=material["wind"] if material else [0,0]))
    return chains


class PhysicsStepper:
    """Fixed-rate, length-constrained particles in local 2D coordinates (+Y down)."""

    def __init__(self, rig):
        self.chains = material_chains(rig)
        self.ranges = {p["id"]: (p["minimum"],p["default"],p["maximum"]) for p in rig["parameters"]}
        self.positions, self.velocities, self.last_gravity = [], [], []
        for chain in self.chains:
            rest = [0j]
            for length, *_ in chain["segments"]:
                rest.append(rest[-1] + length*1j)
            self.positions.append(rest)
            self.velocities.append([0j] * len(rest))
            self.last_gravity.append(1j)
        self.current = {o["axis"]: self.ranges[o["axis"]][1] for c in self.chains for o in c["outputs"]}
        self.previous = self.current.copy()

    def step(self, requested):
        applied = dict(requested)
        self.previous = self.current.copy()
        for index, chain in enumerate(self.chains):
            drive = {"X":0., "Y":0., "ANGLE":0.}
            for link in chain["inputs"]:
                axis = link["axis"]
                lo, default, hi = self.ranges[axis]
                value = min(hi, max(lo, applied.get(axis, default)))
                normalized = (2*(value-lo)/(hi-lo)-1) if hi > lo else 0.
                drive[link["source"]] -= normalized * link["gain"] * chain["normalization"]
            angle = radians(drive["ANGLE"])
            pos, velocity = self.positions[index], self.velocities[index]
            pos[0] = complex(drive["X"], drive["Y"]) * rect(1., -angle)
            gx, gy = chain["gravity"]
            gravity = complex(gx, -gy) * rect(1., -angle)
            rotation = rect(1., phase(gravity/self.last_gravity[index])/5) if gravity else 1.
            if gravity:
                self.last_gravity[index] = gravity
            for tip, (length, mobility, delay, acceleration) in enumerate(chain["segments"], 1):
                old = pos[tip]
                h = delay * 30/PHYSICS_FPS
                force = gravity * acceleration + complex(*chain["wind"])
                offset = (old-pos[tip-1])*rotation + velocity[tip]*h + force*h*h
                pos[tip] = pos[tip-1] + (offset/abs(offset) if offset else 1j)*length
                # Snap horizontal positions within 0.1% of the positive normalization limit to rest.
                if abs(pos[tip].real) < .001 * chain["normalization"]:
                    pos[tip] = complex(0, pos[tip].imag)
                velocity[tip] = (pos[tip]-old)*mobility/h
            parent_direction = pos[-2]-pos[-3] if len(pos)>2 else 1j
            bend = phase((pos[-1]-pos[-2])/parent_direction)
            for link in chain["outputs"]:
                axis = link["axis"]
                lo, _, hi = self.ranges[axis]
                self.current[axis] = applied[axis] = min(hi,max(lo,bend*link["scale"]))
        return self.current.copy()

    def interpolate(self, fraction):
        return {axis: self.previous[axis] + fraction*(value-self.previous[axis])
                for axis,value in self.current.items()}
