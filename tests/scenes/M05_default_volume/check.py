# hython check: the volume without a material. Six slabs (the density-1 box of M05_vdb_density squashed along z,
# thickness d = 0.019, 0.095, 0.19, 0.38, 0.76, 1.52 units) twice, with no backdrop and no light, so the pixels
# are only alpha: the top row has no volume material, the bottom row has kma_volume with absorption = 1 * density
# (extinction 1 per unit). Karma 21's default volume extinguishes like that material: exp(-1.03 * d) measured
# as the transmittance of an emissive backdrop (0.991, 0.983, 0.961, 0.907, 0.819, 0.675 for d = 0.0095 ... 0.38).
# Karma 22 gives the same extinction (docs/h22_issues.md). Karma's own alpha is quantised to 1/4, so Cycles' alpha of
# the default volume is compared with the alpha of the reference material, averaged over 9 x 11 pixels per slab.
# The reference material's alpha is 1 - exp(-d) exactly (0.0188 ... 0.7813): the squashed slabs used to absorb up to 1.22
# times too much, Cycles' object-space volumes dividing the density by the object's scale along (1, 1, 1).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 64)
alpha = img.get_pixels(oiio.FLOAT)[..., 3]
for i in range(6):
    cx = 48 + 8 * (-5 + 2 * i)
    default = float(alpha[11:22, cx - 4:cx + 5].mean())
    reference = float(alpha[43:54, cx - 4:cx + 5].mean())
    assert reference > 0.015 * (1 + 4 * i), f"slab {i}: reference alpha {reference:.4f} is too small"
    assert abs(default - reference) <= 0.08 * reference + 0.004, f"slab {i}: default {default:.4f}, reference {reference:.4f}"
    want = 1 - math.exp(-(0.019, 0.095, 0.19, 0.38, 0.76, 1.52)[i])
    assert abs(reference - want) <= 0.03 * want + 0.002, f"slab {i}: reference alpha {reference:.4f}, 1 - exp(-d) {want:.4f}"
assert alpha[1, 1] == 0 and alpha[62, 94] == 0, "outside the slabs the pixels are empty"
print("M05_default_volume OK")
