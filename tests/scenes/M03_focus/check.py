# hython check: Rect light with shaping:focus 5: emission falls with cos^5 of the angle to the normal.
# Mean of each ring of pixels around the centre (rings 0..7) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.178, 0.1583, 0.1214, 0.0824, 0.0571, 0.0353, 0.0192, 0.0113]
for i, want in enumerate(KARMA, 0):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.1 * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.01096) <= 0.05 * 0.01096, f"mean {a.mean():.5f}, Karma 0.01096"
print("M03_focus OK")
