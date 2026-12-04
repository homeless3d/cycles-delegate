# hython check: object properties authored on single native instance roots, which reach the delegate as instance primvars of the
# propagated prototypes (instances with the same primvar names share one). Balls of radius 0.8 at x = -5, -3, -1, 1, 3, 5 (16 px per
# unit, 192 x 128, centre (96, 64), dome 1):
#   i0 plain: seen                                       i3 cycles holdout_mode "matte": alpha 0
#   i1 karma rendervisibility "-primary": not seen       i4 cycles rendervisibility "primary|shadow": seen
#   i2 karma holdoutmode 1 (matte): alpha 0              i5 karma rendervisibility "shadow": not seen
# The instances without the attribute keep the defaults. Below them (y = -2.5) emissive balls (1, 0.5, 0.25) in light groups, read from the AOVs
# `C.*<L.'a'>` and `C.*<L.'b'>`: a point instancer with cycles:object:lightgroup "a", "b" (x = -4, -2) and a native instance with Karma's
# lpetag "b" (x = 2). Karma only tags real mesh lights, so the groups are only checked for Cycles (as M07_aov_lightgroups). Karma 22 (and 21) applies each Karma-named property to its instance only, as here;
# the Cycles-named holdout_mode (i3) is the delegate's own attribute and Karma does not read it.
import os
import sys

import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)
SEEN = (0, 4)
for i, x in enumerate((-5, -3, -1, 1, 3, 5)):
    r, g, b, a = img.getpixel(int(96 + x * 16), 64)
    if i in SEEN:
        assert a > 0.99 and r > 2 * g and r > 2 * b, f"i{i}: expected the red ball, got {(r, g, b, a)}"
        assert img.getpixel(int(96 + x * 16 + 0.6 * 16), 64)[3] > 0.99 and img.getpixel(int(96 + x * 16 + 1.0 * 16), 64)[3] < 0.01, f"i{i}: wrong size"
    else:
        assert a < 0.01 and max(r, g, b) < 0.01, f"i{i}: expected nothing, got {(r, g, b, a)}"
layers, _ = read_layers(sys.argv[1])
for x, a, b in ((-4, 1, 0), (-2, 0, 1), (2, 0, 1), (0, 0, 0)):
    px, py = int(96 + x * 16), int(64 + 2.5 * 16)
    for name, share in (("C_a", a), ("C_b", b)):
        got = layers[name][py, px, :3]
        want = [share * v for v in (1.0, 0.5, 0.25)]
        assert all(abs(g - w) < 0.03 for g, w in zip(got, want)), f"{name} at x={x}: {got}, expected {want}"
print("M09_native_instance_props OK")
