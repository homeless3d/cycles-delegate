# hython check: a geometry light of intensity 0.4 at 8 samples is sampled as a light. Its rings on the plane are those of
# M03_geometry_light (measured with Karma 22 at intensity 100) times 0.004, and the noise is that of direct light sampling: the
# spread of each ring (std / mean) stays under 0.6. Left to chance hits (before), 95 % of the pixels of the rings were black and
# the spread was 2 to 7 (0.06 at intensity 0.6, just above the cut).
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = {4: 0.5459, 5: 0.4636, 6: 0.3599, 7: 0.2750, 8: 0.2161}
for i, at100 in KARMA.items():
    ring = a[(r >= i) & (r < i + 1)]
    want = 0.004 * at100
    spread = ring.std() / max(ring.mean(), 1e-9)
    assert spread < 0.6, f"ring {i}: noise {spread:.2f} (std / mean), the light is not sampled"
    assert abs(ring.mean() - want) <= 0.15 * want, f"ring {i}: got {ring.mean():.5f}, Karma {want:.5f}"
print("M03_geometry_light_sampling OK")
