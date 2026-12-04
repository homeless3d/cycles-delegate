# hython check: periodic loop is closed, pinned curve reaches its end points. 16 px/unit.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[3] > 0.5

# A periodic cubic bspline over a square of control points (side 3, centre (-3, 0)) is a closed
# rounded loop; at the middle of each side (t = 0.5) the bspline is (p0 + 23 p1 + 23 p2 + p3) / 48,
# i.e. 1.375 from the centre, on all four sides including the one that closes the loop.
for x, y in ((-3, 1.375), (-3, -1.375), (-4.375, 0), (-1.625, 0)):
    assert filled(x, y), f"periodic loop missing at ({x}, {y})"
assert not filled(-3, 0), "periodic loop must be hollow"
# Pinned: the ends reach the first and last control points
assert filled(1.05, -0.95) and filled(5.45, -0.95), "pinned curve does not reach its end points"
print("M02_curve_wrap OK")
