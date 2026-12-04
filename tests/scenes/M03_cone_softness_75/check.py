# hython check: Sphere light, cone 30 degrees, softness 0.75.
# Mean of each ring of pixels around the centre (ring i = i <= r < i + 1, rings 0..3) and of the whole image against Karma 22 (256 spp; further out the pixel filter of Karma, wider than Cycles, dominates). The cone
# softness is UsdLux' angular one (the fade starts at angle * (1 - softness)); the Cycles spot reproduces Karma's curve to a few
# percent (measured for softness 0, 0.25, 0.5, 0.75 and 1 on a 64 x 64 profile, see docs/lessons.md); the edge itself is a
# little sharper than Karma's because its pixel filter is wider.
# Karma 21 vs 22: Karma 21 is about 17 % dimmer in ring 3 (0.0322 against 0.0386); the numbers are Karma 22's, Cycles passes on both versions.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 32 / 2, y + .5 - 32 / 2)
KARMA = [0.1508, 0.1427, 0.0924, 0.0386]
KARMA_MEAN = 0.0045
for i, want in enumerate(KARMA):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.12 * want + 0.0007, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - KARMA_MEAN) <= 0.1 * KARMA_MEAN, f"mean {a.mean():.5f}, Karma {KARMA_MEAN}"
print("M03_cone_softness_75 OK")
