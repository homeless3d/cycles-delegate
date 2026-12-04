# hython check: a vertex primvar on a Catmull-Clark surface is smoothed as the points are, against Karma 22. 7 x 7 px block
# means at seven places of the 256 x 256 image. Interpolated linearly per cage face (as before) the centre is (0.27, 0.06, 0.80),
# far from Karma's blend; the same colours authored face-varying are interpolated linearly by both renderers (measured, not
# tested here).
import sys
import OpenImageIO as oiio
import numpy as np

a = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
KARMA = {(128, 128): (0.531, 0.418, 0.474), (100, 100): (0.537, 0.496, 0.525), (160, 100): (0.535, 0.506, 0.48),
         (100, 160): (0.532, 0.41, 0.462), (160, 160): (0.533, 0.487, 0.359), (128, 90): (0.529, 0.486, 0.508),
         (90, 128): (0.536, 0.462, 0.512)}
for (x, y), want in KARMA.items():
    got = a[y - 3:y + 4, x - 3:x + 4, :3].mean(axis=(0, 1))
    assert all(abs(g - w) < 0.04 for g, w in zip(got, want)), f"at {x, y}: {np.round(got, 3)}, Karma {want}"
print("M02_subdiv_vertex_primvar OK")
