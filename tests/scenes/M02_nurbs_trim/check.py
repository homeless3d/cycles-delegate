# hython check: NurbsPatch trim curves. 16 px/unit, 128x128, centre (64, 64). The loops are a
# diamond |x| + |y| <= 2.7 (counter-clockwise, keeps) and a square hole |x|, |y| <= 0.6 (clockwise).
# Karma ignores trim curves (it draws the whole 6x6 patch), so the expectation is analytic.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 128)

def filled(x, y):
    return img.getpixel(int(math.floor(64 + x * 16)), int(math.floor(64 - y * 16)))[3] > 0.5

for x, y, want in [(0, 0, False), (0.3, -0.3, False), (1.5, 0, True), (-2.4, 0, True), (2.0, 1.0, False),
                   (2.0, 0.4, True), (0, 2.4, True), (0, -2.4, True), (0, 3.0, False), (-2.9, 0, False),
                   (0.7, 0.7, True), (-0.7, -0.7, True), (2.9, 2.9, False), (-2.7, 2.7, False), (0, 0.8, True)]:
    assert filled(x, y) == want, f"({x}, {y}) filled={not want}, expected {want}"
print("M02_nurbs_trim OK")
