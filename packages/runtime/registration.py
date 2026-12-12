"""Pixel-edge coordinate maps for the pinned See-through full-page input."""

SEE_THROUGH_REVISION = "fc4440db7c076518e313f378e28b1504e9886a95"
REGISTERED_WORK = "decomposition/registered-work.png"


def raster_registration(source_size, work_size, rig_size, orientation, request, registered_digest):
    width, height = source_size
    warps = {
        1: (1, 0, 0, 0, 1, 0), 2: (-1, 0, width, 0, 1, 0),
        3: (-1, 0, width, 0, -1, height), 4: (1, 0, 0, 0, -1, height),
        5: (0, 1, 0, 1, 0, 0), 6: (0, -1, height, 1, 0, 0),
        7: (0, -1, height, -1, 0, width), 8: (0, 1, 0, -1, 0, width),
    }
    # Pillow does not transpose an absent or unrecognized EXIF orientation.
    code = orientation if orientation in warps else 1
    expected_work = (height, width) if code >= 5 else (width, height)
    resolution = request["resolution"]
    if (request["sourceRevision"] != SEE_THROUGH_REVISION or tuple(work_size) != expected_work
            or tuple(rig_size) != (resolution, resolution)):
        raise ValueError("provider revision or raster sizes differ from the registration contract")
    a, b, x, c, d, y = warps[code]
    w, h = work_size
    side = max(w, h)
    left, top = (side - w) // 2, (side - h) // 2
    scale = resolution / side
    inverse = side / resolution
    return {
        "kind": "RasterRegistration", "schemaVersion": 1, "coordinates": "top-left-pixel-edges",
        "appliedExifOrientation": code,
        "sourceToWork": [[a, b, x], [c, d, y], [0, 0, 1]],
        "workToSource": [[a, c, -a*x-c*y], [b, d, -b*x-d*y], [0, 0, 1]],
        "workToRig": [[scale, 0, left*scale], [0, scale, top*scale], [0, 0, 1]],
        "rigToWork": [[inverse, 0, -left], [0, inverse, -top], [0, 0, 1]],
        "rigContentBoundsXYXY": [left*scale, top*scale, (left+w)*scale, (top+h)*scale],
        "padLTRB": [left, top, side-w-left, side-h-top],
        "resampling": "identity" if resolution == side else ("opencv-linear" if resolution > side else "opencv-area"),
        "registeredWork": {"path": REGISTERED_WORK, "sha256": registered_digest},
        "scope": "provider input canvas", "generatedPixelCorrespondence": "unknown",
    }
