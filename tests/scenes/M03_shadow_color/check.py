# hython check: UsdLux shadow:color. A sphere light at (6, 0, 6) (intensity 100, radius 0.25), a 1 x 2 occluder at z = 2: its shadow falls
# on the plane around x = -2 (columns 10..13). With shadow:color (1, 0.5, 0.25) the shadow is not black but lit by that share of the
# light. Mean of rows 13..18, columns 10..13, measured with Karma 22: (0.0188, 0.0126, 0.0095); the black shadow (default) is
# 0.0064 in all channels. Cycles has no shadow tint: a second light that casts no shadow carries the share c and the light 1 - c.
# shadow:distance and shadow:falloff (Karma stops casting shadows from occluders farther than `distance` from the lit point, and
# `falloff` changed nothing in Karma 22) are not implemented.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
got = a[13:19, 10:14, :3].reshape(-1, 3).mean(axis=0)
want = (0.0188, 0.0126, 0.0095)
assert all(abs(g - w) <= 0.1 * w for g, w in zip(got, want)), f"shadow region {got}, Karma {want}"
lit = a[13:19, 2:6, :3].reshape(-1, 3).mean(axis=0)
assert all(abs(v - 0.0080) <= 0.0008 for v in lit), f"lit region {lit}, Karma 0.0080 in every channel"
print("M03_shadow_color OK")
