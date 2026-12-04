# hython check: Cylinder light with normalize: the intensity is divided by the area of the tube.
# Mean of each ring of pixels around the centre (rings 3..10) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.0882, 0.0792, 0.0658, 0.0669, 0.0518, 0.0474, 0.0363, 0.0322]
for i, want in enumerate(KARMA, 3):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.25 * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.03136) <= 0.06 * 0.03136, f"mean {a.mean():.5f}, Karma 0.03136"
print("M03_cylinder_normalize OK")
