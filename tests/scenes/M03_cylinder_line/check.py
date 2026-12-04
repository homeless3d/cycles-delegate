# hython check: Cylinder light with treatAsLine: the radius does not matter, the intensity is per unit of length.
# Mean of each ring of pixels around the centre (rings 0..15) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
# Karma's line falls off along and across like an ideal line about 1.5 times as long as `length` (fitted in light.cpp): rings
# 0..10 within 10 %, the outer ones, where the light is below 0.25 of its centre value, within 30 %, the mean within 8 %.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [1.0068, 0.9892, 0.9249, 0.8567, 0.7714, 0.7004, 0.6082, 0.531, 0.4666, 0.4044, 0.36, 0.3157, 0.2769, 0.2407, 0.2169, 0.1904]
for i, want in enumerate(KARMA, 0):
    got = a[(r >= i) & (r < i + 1)].mean()
    tol = 0.10 if i <= 10 else 0.30
    assert abs(got - want) <= tol * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.345) <= 0.08 * 0.345, f"mean {a.mean():.5f}, Karma 0.345"
print("M03_cylinder_line OK")
