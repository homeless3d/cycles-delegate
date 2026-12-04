# hython check: a 2 x 2 rect light (intensity 100) with a Karma gel light filter (kma_lfilter_gel, found through the light's
# `light:filters`): tint (1, 0.5, 0.25), intensity 2, exposure +1, so the colour is scaled by (4, 2, 1). Red ring means (ring i =
# i <= r < i + 1 pixels from the centre, i = 2..14) measured with Karma 22; green and blue are exactly 1/2 and 1/4 of them.
# Barn door, gobo, blocker and attenuation filters are not supported (Cycles has no light filters, those depend on where the
# lit point is); gel saturation, gamma, contrast and brightness are not read either.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [12.1524, 10.5643, 8.7247, 7.2956, 5.6903, 4.4317, 3.5377, 2.732, 2.2259, 1.766, 1.3937, 1.0952, 0.8953]
for i, want in zip(range(2, 15), KARMA):
    ring = (r >= i) & (r < i + 1)
    got = a[..., 0][ring].mean()
    assert abs(got - want) <= 0.06 * want, f"red ring {i}: got {got:.4f}, Karma {want:.4f}"
    assert abs(a[..., 1][ring].mean() / got - 0.5) < 0.01 and abs(a[..., 2][ring].mean() / got - 0.25) < 0.01
print("M03_light_filter_gel OK")
