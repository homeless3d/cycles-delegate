# hython check: Cylinder light along X, 6 long, radius 0.25: an emissive tube.
# Mean of each ring of pixels around the centre (rings 3..10) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.0832, 0.075, 0.0623, 0.0635, 0.0492, 0.0448, 0.0342, 0.0303]
for i, want in enumerate(KARMA, 3):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.25 * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.02971) <= 0.06 * 0.02971, f"mean {a.mean():.5f}, Karma 0.02971"
print("M03_cylinder OK")
