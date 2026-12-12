"""Estimate where a source cut needs backing during a small swing from its upper attachment."""
import numpy as np
from PIL import Image
from scipy import ndimage


def exposed_hair(front, angles):
    a = np.asarray(front)
    if a.ndim != 2 or a.dtype!=np.uint8 or not angles:
        raise ValueError("A registered 8-bit moving mask and at least one swing angle are required")
    y,x = np.where(a>=128)
    if not len(x):
        raise ValueError("The moving cut has no solid attachment")
    top = y <= np.quantile(y,.05)
    pivot = (float(np.median(x[top])),float(np.median(y[top])))
    cover = Image.fromarray(a)
    minimum = a.copy()
    for angle in angles:
        moved = cover.rotate(angle,Image.Resampling.BICUBIC,center=pivot)
        minimum = np.minimum(minimum,np.asarray(moved))
    # New opaque pixels underneath a translucent source edge change the neutral image.
    # Those pixels require alpha-aware repair and remain explicitly unresolved.
    return (a==255) & (minimum<255),pivot


def moving_reveal(moving, cover, prediction, uncertain, angles, pivot):
    """Find concealed *moving* material in its neutral coordinates, using an inverse sweep."""
    cover = np.asarray(cover)
    if cover.shape != moving.shape or cover.dtype != np.uint8 or (cover[moving>0] != 0).any():
        raise ValueError("Moving and covering cuts must be disjoint on the same pixel grid")
    cover_image = Image.fromarray(cover)
    exposed = np.zeros(cover.shape,bool)
    for angle in angles:
        # A material point p rotates into the scene. To inspect scene opacity at
        # its destination, pull the stationary cover back into the moving frame.
        local = cover_image.rotate(-angle,Image.Resampling.BICUBIC,center=pivot)
        exposed |= (cover==255) & (np.asarray(local)<255)
    visible = moving > 0
    supported = backing_request(exposed,cover,visible,prediction,uncertain)
    # Continue broad painted volumes farther than narrow tips. Each inscribed
    # disk may grow by at most one original radius underneath the covering part.
    thickness = ndimage.distance_transform_edt(np.pad(moving>=128,1))[1:-1,1:-1]
    allowed = np.zeros(cover.shape, bool)
    radius = 1.
    maximum = thickness.max()
    while radius <= maximum:
        core = thickness >= radius
        allowed |= ndimage.distance_transform_edt(~core) <= 2*radius
        radius *= 1.5
    return exposed, supported & allowed


def backing_request(exposure, front, visible_receiver, registered_prediction, unresolved):
    if not (exposure.shape==front.shape==visible_receiver.shape==registered_prediction.shape==unresolved.shape):
        raise ValueError("All coverage inputs must use the original pixel grid")
    if not visible_receiver.any() or (visible_receiver & (front>0)).any():
        raise ValueError("Expected a visible receiver disjoint from the moving material")
    # Growth can only reach the hidden region from observed receiver material.
    # An isolated network prediction in another opening is insufficient.
    predicted = registered_prediction>=192
    # Unassigned antialiased edge pixels can bridge two valid source masks.
    # They permit connectivity but never enter the generated patch.
    path = predicted & ((front>0) | unresolved)
    connected = ndimage.binary_propagation(visible_receiver,mask=visible_receiver|path)
    return exposure & (front==255) & predicted & connected


def ordered_backings(exposure,front,surfaces,unresolved):
    """Allocate overlapping completed surfaces in draw order, above the rearmost material."""
    assigned = np.zeros(exposure.shape,bool)
    result = {}
    for key,visible,alpha in reversed(surfaces):
        support = backing_request(exposure,front,visible,alpha,unresolved)
        result[key] = support & ~assigned
        assigned |= support
    return result


def exclusive_fragment_claims(supports, front_of=None):
    """Resolve two siblings only when their visible junction establishes one direction."""
    if len(supports)==2 and front_of:
        pairs = [(front,back) for front,back in front_of.items()
                 if front in supports and back in supports and front!=back]
        if len(pairs)==1:
            front,back = pairs[0]
            return {front:supports[front],back:supports[back] & ~supports[front]},np.zeros_like(supports[front])
    collision = np.zeros_like(next(iter(supports.values())), dtype=bool)
    claimed = collision.copy()
    for support in supports.values():
        collision |= claimed & support
        claimed |= support
    return {key: support & ~collision for key, support in supports.items()}, collision
