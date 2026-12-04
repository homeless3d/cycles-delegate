# hython check: Sphere light with a 30 degree cone and softness 0.5 (the outer half of the angle fades).
# Mean of each ring of pixels around the centre (rings 0..3) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.1522, 0.1438, 0.1129, 0.0448]
for i, want in enumerate(KARMA, 0):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.12 * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.00504) <= 0.1 * 0.00504, f"mean {a.mean():.5f}, Karma 0.00504"
print("M03_cone_softness OK")
