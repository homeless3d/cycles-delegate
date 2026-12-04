# hython check: the generated st of a NurbsPatch. 16 px/unit, 192x96, centre (96, 48). The pixel is (s, t, 0).
# Karma draws a patch as the plain mesh of its control points, and Karma 22 (the reference), as on any mesh with no `st`,
# reads the parametric coordinates of each face, so the texture repeats once per face of that mesh, whatever the
# knots: the 2x3 patches show 2 tiles, the bicubic 4x4 patch 3x3, and the uneven knots 0, 0.25, 1 leave the seam at
# the middle row of control points (measured with Karma 22: this check passes on its image). Karma 21 reads (0, 0) everywhere.
# An own st is used as authored, in both.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def st(x, y):
    p = img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(48 - y * 16)))
    assert p[3] > 0.99, f"({x}, {y}) is not covered"
    return p[0], p[1]

def centre(x, y):
    # world coordinates of the centre of the pixel containing (x, y)
    return (math.floor(96 + x * 16) + 0.5 - 96) / 16, (48 - math.floor(48 - y * 16) - 0.5) / 16

def expect(name, x, y, want):
    got = st(x, y)
    assert abs(got[0] - want[0]) < 0.03 and abs(got[1] - want[1]) < 0.03, \
        f"{name} at ({x}, {y}): st ({got[0]:.3f}, {got[1]:.3f}), expected ({want[0]:.3f}, {want[1]:.3f})"

# 2x3: one tile across u, two along v, the seam at y = 0, for both knot vectors
for name, x0 in (("knots 0..2", -5.5), ("uneven knots", -3)):
    for x, y in [(0.25, 1.75), (1.75, 1.75), (0.25, 0.25), (1.75, 0.25), (0.25, -0.25), (1.75, -0.25), (0.25, -1.75), (1.75, -1.75)]:
        cx, cy = centre(x0 + x, y)
        expect(name, x0 + x, y, ((cx - x0) / 2, (cy + 2) / 2 % 1))

# bicubic: three tiles each way, 1 x 1.333 units
for x in (-0.3, 0.3, 0.7, 1.3, 1.7, 2.3):
    for y in (-1.8, -0.9, -0.4, 0.4, 0.9, 1.8):
        cx, cy = centre(x, y)
        expect("bicubic", x, y, ((cx + 0.5) % 1, (cy + 2) / (4 / 3) % 1))

# own st: continuous, once over the patch
for x in (3.2, 4.8):
    for y in (-1.8, -0.2, 0.2, 1.8):
        cx, cy = centre(x, y)
        expect("own st", x, y, ((cx - 3) / 2, (cy + 2) / 4))
print("M02_nurbs_st OK")
