"""Infer a concealed cheek edge between a visible ear attachment and a drawn jaw."""
from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator


@dataclass(frozen=True)
class CheekContour:
    rows: np.ndarray
    inside: np.ndarray
    lateral: np.ndarray
    guide: Image.Image


def _common_color(pixels):
    colors,counts = np.unique(pixels,return_counts=True,axis=0)
    peak = counts.argmax()
    return colors[peak], counts[peak]/counts.sum()


def _ear_contact(ears,cover,outside,face_width):
    ear_rows = []
    for y in np.flatnonzero(np.any(ears & outside,axis=1)):
        ear = np.flatnonzero(ears[y] & outside)
        hair = np.flatnonzero(cover[y])
        if len(ear)<3 or not len(hair):
            continue
        distance = ear[0]-hair[-1]
        if 0 < distance <= max(4,.016*face_width):
            ear_rows.append((y,hair[-1]))
    if len(ear_rows)<max(8,.05*face_width):
        return None
    ear_rows = np.asarray(ear_rows)
    if np.diff(ear_rows[:,0]).max()>max(4,.035*face_width):
        return None
    return ear_rows


def _supported_start(contact, curve, first, thickness):
    """Follow a measured attachment above the first fitted knot while its tangent agrees."""
    origin = float(curve(first))
    tangent = float(curve.derivative()(first))
    tolerance = max(1., .15*thickness)
    start = first
    for row, x in reversed(contact[contact[:,0] < first]):
        if row != start-1 or abs(x-(origin+tangent*(row-first))) > tolerance:
            break
        start = int(row)
    return start


def _jaw_stroke(rgb,field,paint,cover,outside,face_width,first_row,last_row):
    jaw = []
    for y in range(first_row,last_row+1):
        field_row = np.flatnonzero(field[y] & outside)
        if not len(field_row):
            continue
        left = field_row[-1]+1
        horizon = max(6,round(.09*face_width))
        strip = rgb[y,left:left+horizon].astype(float)
        if len(strip)<5:
            continue
        # A drawn line forms a contiguous, relatively uniform contrasting run.
        contrast = np.linalg.norm(strip-paint,axis=1)
        start = np.flatnonzero(contrast[:4]>55)
        if not len(start):
            continue
        start = int(start[0])
        ink = np.median(strip[start+1:start+4],axis=0)
        if np.linalg.norm(ink-paint)<70:
            continue
        stops = np.flatnonzero(np.linalg.norm(strip[start+2:]-ink,axis=1)>10)
        if not len(stops):
            continue
        length = start+2+int(stops[0])
        if length<3 or np.any(cover[y,left-2:left+length+4]):
            continue
        jaw.append((y,left+length-.5,length,ink))
    if len(jaw)<max(8,.035*face_width):
        return None
    # Use the first uninterrupted exposed section. Other contours near the chin
    # or collar do not constrain the same interrupted line.
    breaks = np.flatnonzero(np.diff([r[0] for r in jaw])>max(3,.016*face_width))
    groups = np.split(np.arange(len(jaw)),breaks+1)
    usable = next((g for g in groups if len(g)>=max(8,.035*face_width)),None)
    if usable is None:
        return None
    return [jaw[i] for i in usable]


def infer_cheek_contour(original,face,ears,cover):
    """Return a bounded row interval, interior mask and local color guide, or no inference."""
    fy,fx = np.nonzero(face)
    my,mx = np.nonzero(cover)
    if not len(fy) or not len(my) or not np.any(ears):
        return None
    mirror = np.median(mx)<np.median(fx)
    direction = slice(None,None,-1 if mirror else 1)
    face,ears,cover = (m[:,direction] for m in (face,ears,cover))
    rgb = np.asarray(original.convert("RGB"))[:,direction]
    center = np.median(np.nonzero(face)[1])
    face_width = np.ptp(fx)+1
    paint,confidence = _common_color(rgb[face])
    if confidence < .45:
        return None
    # Flat paint provides a measurable skin-to-ink transition at the exposed jaw.
    field = (np.max(np.abs(rgb.astype(np.int16)-paint),axis=2)<=4) & face
    outside = np.arange(face.shape[1])>center+.12*face_width
    contact = _ear_contact(ears,cover,outside,face_width)
    if contact is None:
        return None
    # Estimate the curve from the stable body of the attachment, away from its tips.
    trim = max(1,len(contact)//12)
    ear_rows = contact[trim:-trim]
    segment = _jaw_stroke(rgb,field,paint,cover,outside,face_width,int(ear_rows[-1,0])+1,int(fy.max()))
    if segment is None:
        return None
    jaw_rows = np.asarray([[r[0],r[1]] for r in segment])
    gap = jaw_rows[0,0]-ear_rows[-1,0]
    if not 0 < gap < min(.65*face_width,2*np.ptp(ear_rows[:,0])) or jaw_rows[0,1]>=ear_rows[-1,1]:
        return None
    slope = np.polyfit(jaw_rows[:,0],jaw_rows[:,1],1)[0]
    widths = np.array([r[2] for r in segment])/np.hypot(1,slope)
    thickness = np.median(widths)
    ink = np.median([r[3] for r in segment],axis=0)
    if (slope>=0 or thickness<1 or thickness>.06*face_width or
            np.median(np.abs(widths-thickness))>.3*thickness or
            np.median([np.linalg.norm(r[3]-ink) for r in segment])>12):
        return None
    samples = []
    for rows in (ear_rows,jaw_rows):
        for group in np.array_split(rows,max(2,len(rows)//max(5,round(.035*face_width)))):
            samples.append(np.median(group,axis=0))
    ys,xs = np.asarray(samples).T
    if np.any(np.diff(xs)>max(3,.015*face_width)):
        return None
    curve = PchipInterpolator(ys,xs,extrapolate=False)
    first = int(np.ceil(ys[0]))
    start = _supported_start(contact,curve,first,thickness)
    rows = np.arange(start,int(np.floor(ys[-1]))+1)
    measured = np.maximum(rows,first)
    slope = curve.derivative()(measured)
    edge = curve(measured)+(rows-measured)*slope
    distance = (edge[:,None]-np.arange(face.shape[1]))/np.hypot(1,slope)[:,None]
    interior = distance>=0
    ink_weight = np.clip(thickness+.5-distance,0,1)[:,:,None]
    color = np.rint(paint+(ink-paint)*ink_weight).astype(np.uint8)
    guide = np.zeros((*face.shape,4),np.uint8)
    guide[rows,:,:3] = color
    guide[rows,:,3] = 255*(interior & cover[rows] & outside)
    return CheekContour(rows,interior[:,direction],outside[direction],Image.fromarray(guide[:,direction].copy()))


def refine_receivers(parts,face_key,contour):
    """Reassign only covered pixels already allocated to face, ears or rear hair."""
    rows = contour.rows
    transfer = np.zeros_like(contour.inside)
    backing = np.zeros_like(transfer)
    reached_face = False
    candidates = []
    for key,name,support,hidden in parts:
        if key==face_key:
            reached_face = True
        if not reached_face or (key!=face_key and name not in ("ears","back hair")):
            continue
        candidates.append((key,support,hidden))
        transfer |= hidden[rows]
        if key!=face_key:
            backing |= support
    transfer &= contour.lateral & (contour.inside | backing)
    pending = transfer.copy()
    for key,support,hidden in candidates:
        chosen = pending & (contour.inside if key==face_key else support)
        hidden[rows] = (hidden[rows] & ~transfer) | chosen
        pending &= ~chosen
    if pending.any():
        raise ValueError("Unassigned backing after cheek contour refinement")
