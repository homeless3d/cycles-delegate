# hython check: a 2 x 2 mesh light, intensity 100, normalize, exposure +1, colour (1, 0.5, 0.25): the radiance is
# 100 * 2 / area (area 4) = 50 in red, half in green, a quarter in blue. Ring means (ring i = i <= r < i + 1
# pixels around the centre) measured with Karma 22 (red channel; green and blue are exactly 1/2 and 1/4).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = {6: 0.6938, 7: 0.554, 8: 0.4457, 9: 0.3495, 10: 0.2907, 11: 0.2136, 12: 0.1687, 13: 0.1318, 14: 0.1104}
for i, want in KARMA.items():
    got = a[..., 0][(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.1 * want + 0.002, f"red ring {i}: got {got:.4f}, Karma {want:.4f}"
ring = (r >= 6) & (r < 15)
assert abs(a[..., 1][ring].mean() / a[..., 0][ring].mean() - 0.5) < 0.02
assert abs(a[..., 2][ring].mean() / a[..., 0][ring].mean() - 0.25) < 0.02
print("M03_geometry_light_normalize OK")
