"""Build RigIR mesh keys for lateral bending about a two-point attachment."""
import numpy as np


def bend_keyforms(mesh, parameter, attachment, tip, excursion):
    points = np.asarray(mesh["vertices"], dtype=float)
    roots = np.asarray(attachment, dtype=float)
    tip = np.asarray(tip, dtype=float)
    excursion = np.asarray(excursion, dtype=float)
    if roots.shape != (2,2) or tip.shape != (2,) or excursion.shape != (2,):
        raise ValueError("Expected two attachment points, one tip and one displacement")
    if points.ndim != 2 or points.shape[1] != 2 or not all(
        np.isfinite(arr).all() for arr in (points,roots,tip,excursion)
    ):
        raise ValueError("Expected finite 2D coordinates")
    across = roots[1] - roots[0]
    normal = np.array([-across[1],across[0]])
    length = np.linalg.norm(normal)
    if length <= 1e-8:
        raise ValueError("The attachment points must be distinct")
    normal /= length
    span = (tip-roots[0]) @ normal
    if abs(span) <= 1e-8:
        raise ValueError("The tip must lie away from the attachment line")
    u = np.clip((points-roots[0]) @ normal / span, 0, 1)
    # Normalized cantilever deflection for a tip load. Both displacement and
    # slope vanish at the attachment, and the tip reaches the requested excursion.
    displacement = (u*u*(3-u)/2)[:,None] * excursion
    return [{"meshId":mesh["id"], "coordinates":{parameter:value},
             "positions":(points+value*displacement).tolist()}
            for value in (-1,0,1)]
