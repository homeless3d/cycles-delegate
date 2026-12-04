# hython check: displayColor per control point of NurbsPatches. 16 px/unit, 192x96, centre (96, 48), ambient light 0.5, on which the
# default surface gives 0.197 * colour + 0.016 (Karma 22, M03_default_surface). Karma 21 draws the control mesh with the colour of
# each control point (measured: the hue of every corner of the order 2 patch is the authored one), which is the surface itself
# for order 2. The bicubic Bezier patch has a colour linear in x and y on a regular grid of control points, so the surface (a
# blend of the control points) has the same colour at every point as the control mesh does.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)


def centre(x, y):
    return (math.floor(96 + x * 16) + 0.5 - 96) / 16, (48 - math.floor(48 - y * 16) - 0.5) / 16


def near(name, x, y, colour):
    cx, cy = centre(x, y)
    p = img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(48 - y * 16)))
    want = [0.197 * c + 0.016 for c in colour(cx, cy)]
    assert all(abs(g - w) < 0.02 for g, w in zip(p[:3], want)), f"{name} at ({x}, {y}): got {p[:3]}, expected {want}"


# order 2, 2 x 3 control points: bilinear between the colours of the control points (u across, v up; v knots 0, 1, 2)
C = [[(1, 0, 0), (0, 1, 0)], [(0, 0, 1), (1, 1, 0)], [(1, 0, 1), (0, 1, 1)]]


def bilinear(cx, cy):
    u = (cx + 5.5) / 2
    v = (cy + 2) / 2
    j = min(int(v), 1)
    fv = v - j
    return tuple((C[j][0][k] * (1 - u) + C[j][1][k] * u) * (1 - fv) + (C[j + 1][0][k] * (1 - u) + C[j + 1][1][k] * u) * fv for k in range(3))


for x in (-5.2, -4.5, -3.8):
    for y in (-1.8, -0.6, 0.4, 1.7):
        near("bilinear patch", x, y, bilinear)


def ramp(cx, cy):
    return ((cx + 2.5) / 3, (cy + 2) / 4, 0)


for x in (-2.2, -1, 0.2):
    for y in (-1.8, -0.4, 1.0, 1.8):
        near("bicubic patch", x, y, ramp)

for x, y in ((3.4, -1.5), (4, 0), (4.6, 1.5)):
    near("constant", x, y, lambda cx, cy: (0.2, 0.6, 1))
print("M02_nurbs_displaycolor OK")
