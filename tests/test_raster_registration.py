import unittest
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from packages.runtime.registration import SEE_THROUGH_REVISION, raster_registration


class RegistrationTest(unittest.TestCase):
    def test_pixel_centres_match_oriented_png_and_odd_padding(self):
        source = np.arange(5 * 8, dtype=np.uint8).reshape(5, 8)
        for orientation in range(1, 9):
            image = Image.fromarray(source)
            exif = image.getexif()
            exif[274] = orientation
            stream = BytesIO()
            image.save(stream, format="PNG", exif=exif)
            stream.seek(0)
            with Image.open(stream) as png:
                work = ImageOps.exif_transpose(png)
            for resolution in (5, 8, 17):
                with self.subTest(orientation=orientation, resolution=resolution):
                    request = {"sourceRevision": SEE_THROUGH_REVISION, "resolution": resolution}
                    reg = raster_registration(image.size, work.size, (resolution,) * 2, orientation, request, "test")
                    ys, xs = np.indices(source.shape)
                    centres = np.stack((xs.ravel() + .5, ys.ravel() + .5, np.ones(source.size)))
                    oriented = reg["sourceToWork"] @ centres
                    sampled = np.asarray(work)[oriented[1].astype(int), oriented[0].astype(int)]
                    np.testing.assert_array_equal(sampled, source.ravel())
                    back = reg["workToSource"] @ oriented
                    np.testing.assert_allclose(back, centres, rtol=0, atol=1e-10)
                    pad = reg["padLTRB"]
                    self.assertEqual(pad, [0, 1, 0, 2] if orientation < 5 else [1, 0, 2, 0])
                    points = np.column_stack((oriented, [0, 0, 1], [work.width, work.height, 1]))
                    registered = reg["workToRig"] @ points
                    np.testing.assert_allclose(reg["rigToWork"] @ registered, points, rtol=0, atol=1e-10)
                    np.testing.assert_allclose(registered[:2, -2:].T.ravel(), reg["rigContentBoundsXYXY"])

    def test_rejects_mismatched_provider_or_dimensions(self):
        for rev, work, canvas in [("other", (7, 9), (8, 8)), (SEE_THROUGH_REVISION, (9, 7), (8, 8)),
                                  (SEE_THROUGH_REVISION, (7, 9), (8, 7))]:
            with self.assertRaisesRegex(ValueError, "registration contract"):
                raster_registration((7, 9), work, canvas, 1, {"sourceRevision": rev, "resolution": 8}, "test")
