# hython check: a camera inside a fog hidden from camera rays (scene.usda). Karma 22 (22.0.466, 256 samples): the camera rays cross
# the fog untouched (backdrop 1.020, as without the fog plus the sun's gloss on it, attenuated), while the panel's shadow rays, which
# start inside the fog, cross its 15 units: 0.0714 = 0.321 (the panel without fog) * exp(-1.5). Cycles put a volume around the camera in
# the volume stack only when camera rays see it, so the panel's shadow rays did not cross it (0.321); core patch 0031 keeps it there and
# skips it for the ray types it is hidden from.
# Variant: the fog seen by camera rays only (`primary`): the camera rays cross 5 units, exp(-0.5) = 0.607 of the image without fog
# (backdrop 1.103 * 0.607, panel 0.321 * 0.607), the shadow rays none. Karma 22 gives 0.546 and 0.160, 0.82 of that, as in
# M05_camera_in_fog (its uniform volumes take 4 samples per ray); the check is analytic there.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant


def mean(img, x0, x1, y0=8, y1=24):
    return sum(img.getpixel(x, y)[0] for x in range(x0, x1) for y in range(y0, y1)) / ((x1 - x0) * (y1 - y0))


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 32)
backdrop, panel = mean(img, 8, 40), mean(img, 56, 88)
assert abs(backdrop - 1.020) <= 0.03, f"backdrop {backdrop:.4f}: the camera rays must not cross the fog (Karma 1.020)"
assert abs(panel - 0.0714) <= 0.1 * 0.0714, f"panel {panel:.4f}: its shadow rays cross 15 units of fog (Karma 0.0714, 0.321 without)"
print(f"-primary: backdrop {backdrop:.4f} (Karma 1.020), panel {panel:.4f} (Karma 0.0714)")

seen, _, _ = variant.render(HERE, "", "primary", meta="metersPerUnit = 1",
                            prims='over "World"\n{\n    over "inside"\n    {\n        string primvars:karma:object:rendervisibility = "primary"\n    }\n}\n')
t = math.exp(-0.5)
backdrop, panel = mean(seen, 8, 40), mean(seen, 56, 88)
assert abs(backdrop - 1.103 * t) <= 0.05 * 1.103 * t, f"primary: backdrop {backdrop:.4f}, expected {1.103 * t:.4f}"
assert abs(panel - 0.321 * t) <= 0.05 * 0.321 * t, f"primary: panel {panel:.4f}, expected {0.321 * t:.4f}"
print(f"primary: backdrop {backdrop:.4f}, panel {panel:.4f} (analytic {1.103 * t:.4f}, {0.321 * t:.4f})")
print("M09_camera_in_hidden_volume OK")
