# hython check: two copies of a box VDB (density 1 for |x|,|y|,|z| < 0.95, a ray through the middle
# crosses 1.9 units) in front of an emissive backdrop. Left box: kma_volume absorption = 0.5 *
# density, so the transmittance is exp(-0.5 * 1.9) = 0.387 (analytic; Karma gave 0.40 on this scene,
# its pixel samples are too coarse to calibrate against). Right box: no material, default smoke.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
px = lambda x, y: img.getpixel(x, y)[0]
bg = px(16, 16)  # between the boxes: the backdrop seen directly
assert bg > 1.0, f"backdrop {bg}"
assert abs(px(1, 16) - bg) < 0.02 * bg and abs(px(16, 2) - bg) < 0.02 * bg, "backdrop is not uniform"

want = math.exp(-0.5 * 1.9)
got = px(6, 16) / bg
assert abs(got - want) < 0.06 * want, f"absorbing box transmittance {got:.3f}, analytic {want:.3f}"
assert px(6, 6) > 0.98 * bg, "pixel above the box must see the backdrop"

default = px(26, 16) / bg
assert 0.05 < default < 0.9, f"default volume transmittance {default:.3f} (expected visible smoke)"
print("M05_vdb_density OK")
