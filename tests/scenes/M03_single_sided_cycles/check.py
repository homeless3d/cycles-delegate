# hython check: a rect light turned away from the plane, Single Sided off (inputs:cycles:light:single_sided = 0; Karma alias
# inputs:karma:light:singlesided): lights the plane like the one facing it. Ring means (ring i = i <= r < i + 1 pixels from the
# centre) measured with Karma 22, the same as M03_rect.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = [0.9407, 0.9068, 0.7927, 0.6806, 0.5542, 0.459, 0.3536, 0.2736, 0.2176, 0.1676, 0.1364, 0.1082]
for i, want in enumerate(KARMA):
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.06 * want + 0.003, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
print("M03_single_sided_cycles OK")
