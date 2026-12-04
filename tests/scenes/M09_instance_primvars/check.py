# hython check: per-instance primvars of PointInstancers (the SOP Import's `vertex` arrays reach Hydra as instance primvars). 16 px per
# unit, 192 x 128, centre (96, 64), dome 1 so the pixel is the value.
#   row y = 3   float `myval` 0.1, 0.4, 0.7, 1.0 read by UsdPrimvarReader_float
#   row y = 1   color3f `tint` read by UsdPrimvarReader_float3 (x < 0) and ND_geompropvalue_color3 (x > 0)
#   row y = -1  `displayColor` on squares without a material
#   row y = -3  the prototype has its own constant `myval` 0.9 and the instances 0.2 and 0.5: 0.9 wins (Karma 22 as well)
# Values are analytic; Karma 22 (64 samples, means over a square; Karma 21 within noise) gives: 0.099, 0.417,
# 0.700, 1.013 for `myval`, the same tints, the same prototype-wins 0.89 / 0.92 (and displayColor the same colours at 0.43 of the value: Karma's
# default surface, which the delegate now has too).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def pixel(x, y):
    return img.getpixel(int(96 + x * 16), int(64 - y * 16))


def near(x, y, want, name, tol=0.03):
    got = pixel(x, y)
    assert got[3] > 0.99 and all(abs(g - w) < tol for g, w in zip(got[:3], want)), f"{name}: {tuple(round(v, 3) for v in got)}, expected {want}"


for x, v in zip((-4.5, -1.5, 1.5, 4.5), (0.1, 0.4, 0.7, 1.0)):
    near(x, 3, (v, v, v), f"myval at x={x}")
for x, c in zip((-4.5, -1.5, 1.5, 4.5), ((1, 0, 0), (0, 0.5, 1), (0, 1, 0), (1, 1, 0))):
    near(x, 1, c, f"tint at x={x}")
# no material: Karma's default surface under a dome of 1 (Karma 22: region means of its render for the comparison gallery, 3x supersampled, 2026-11-10);
# its gloss makes one pixel at 32 samples vary by about 0.03
for x, c in zip((-4.5, -1.5, 1.5, 4.5), ((0.432, 0.035, 0.035), (0.032, 0.428, 0.032), (0.034, 0.034, 0.428), (0.433, 0.433, 0.033))):
    near(x, -1, c, f"displayColor at x={x}", tol=0.04)
for x in (-4.5, -1.5):
    near(x, -3, (0.9, 0.9, 0.9), f"the prototype's own myval at x={x}")
for x in (1.5, 4.5):
    assert pixel(x, -3)[3] < 0.01, "nothing is there"
# each square is 1.4 wide
for y in (3, 1, -1):
    assert pixel(-4.5 + 0.6, y)[3] > 0.99 and pixel(-4.5 + 0.8, y)[3] < 0.01, f"square edge on row {y}"
print("M09_instance_primvars OK")
