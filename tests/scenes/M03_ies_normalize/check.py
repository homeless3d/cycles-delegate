# hython check: IES profile with shaping:ies:normalize: the profile only shapes the light, whatever its candela values.
# Mean of each ring of pixels around the centre (rings 0..5) and of the whole image, against
# Karma on this scene (256 spp, tools make no difference: single Karma pixels are too noisy).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.6351, 0.5144, 0.378, 0.2155, 0.1131, 0.0577]
for i, want in enumerate(KARMA, 0):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.15 * want + 0.0005, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
assert abs(a.mean() - 0.02470) <= 0.1 * 0.02470, f"mean {a.mean():.5f}, Karma 0.02470"
print("M03_ies_normalize OK")
