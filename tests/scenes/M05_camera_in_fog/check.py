# hython check: camera inside the fog. The orthographic camera (z=0, clipping range 0.01 ..) is inside a closed
# cube of size 20 with a volume-only material (kma_volume absorption 0.1, primvars:karma:object:volumeuniform) and
# an emissive backdrop of 1.0 at z=-5: the rays start inside the medium and cross 5 units, transmittance
# exp(-0.5) = 0.607 (analytic). Karma 21 gives 0.5 (uniform volumes take 4 samples per ray there); Karma 22 gives the same, 0.5
# (measured on Karma 22.0.466, 2026-11-08).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 32)
want = math.exp(-0.5)
for x, y in ((48, 16), (10, 10), (90, 25)):
    got = img.getpixel(x, y)[0]
    assert abs(got - want) <= 0.03 * want, f"({x}, {y}): {got:.4f}, analytic {want:.4f}"
print("M05_camera_in_fog OK")
