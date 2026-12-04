# hython check: a NurbsPatch periodic in U and V closes without a seam. 16 px/unit, 128x128, centre
# (64, 64). The ring seen along the axis lies between two rounded squares: half-side 1.4 and 2.6 along
# the axes, 0.75 * sqrt(2) times that on the diagonals (a uniform quadratic B-spline passes through 3/4
# of its corner control points). Karma tessellates this patch into a lopsided shape (it does not wrap
# the periodic domain), so the expectations are analytic and Cycles' image is the one that follows USD.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 128)

def pixel(x, y):
    return img.getpixel(int(math.floor(64 + x * 16)), int(math.floor(64 - y * 16)))

def filled(x, y):
    return pixel(x, y)[3] > 0.5

def lum(x, y):
    p = pixel(x, y)
    return p[1] / p[3]

assert not filled(0, 0), "the hole is covered"
d = 0.75 * math.sqrt(2)
for angle, inner, outer in [(0, 1.4, 2.6), (90, 1.4, 2.6), (180, 1.4, 2.6), (270, 1.4, 2.6),
                            (45, 1.4 * d, 2.6 * d), (135, 1.4 * d, 2.6 * d), (225, 1.4 * d, 2.6 * d), (315, 1.4 * d, 2.6 * d)]:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    for r in (inner + 0.2, (inner + outer) / 2, outer - 0.2):
        assert filled(r * c, r * s), f"angle {angle}: ring missing at radius {r:.2f}"
    for r in (inner - 0.15, outer + 0.15):
        assert not filled(r * c, r * s), f"angle {angle}: covered at radius {r:.2f}"

# no seam: the shading across the U seam (the +Y spoke) and the V seam (the crest circle of radius 2 on
# the axes) is as smooth as anywhere else, and the four quarters of the ring look alike
spokes = [lum(2.0, 0.05), lum(-0.05, 2.0), lum(-2.0, 0.05), lum(0.05, -2.0)]
assert max(spokes) - min(spokes) < 0.05 * max(spokes), f"quarters differ: {spokes}"
assert abs(lum(-0.12, 2.0) - lum(0.12, 2.0)) < 0.05 * lum(0.12, 2.0), "seam along the +Y spoke"
for r in (1.9, 2.0, 2.1):
    assert abs(lum(r, 0.8) - lum(r, 1.0)) < 0.06 * lum(r, 1.0), f"seam along the crest circle at radius {r}"
print("M02_nurbs_closed OK")
