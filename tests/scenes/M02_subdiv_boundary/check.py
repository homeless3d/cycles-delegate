# hython check: interpolateBoundary on an open Catmull-Clark grid (3x3 quads of 3x3 units). 16 px/unit,
# 192x80, centre (96, 40). Karma 21 gives: none keeps only the middle quad (the faces that touch the
# boundary have no limit surface), edgeOnly keeps the edges and rounds the corners, edgeAndCorner (USD's
# default) keeps the corners too. Its covered areas, less the ~0.039 units per unit of perimeter that its
# alpha spreads over the edge, are 1.06, 8.77 and 9.0 units; these are the exact ones.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 80)

def filled(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(40 - y * 16)))[3] > 0.5

def area(cx):
    total = 0.0
    for y in range(80):
        for x in range(192):
            if abs((x + 0.5 - 96) / 16 - cx) < 2.25:
                total += img.getpixel(x, y)[3]
    return total / 256

for name, cx, want in [("none", -4.5, 1.0), ("edgeOnly", 0, 8.67), ("edgeAndCorner", 4.5, 9.0)]:
    got = area(cx)
    assert abs(got - want) < 0.2, f"{name}: area {got:.2f}, expected {want}"

assert filled(-4.5, 0) and not filled(-4.5 + 1.2, 1.2) and not filled(-4.5 + 1.3, 0), "none keeps more than the middle quad"
assert filled(1.3, 0) and not filled(1.45, 1.45), "edgeOnly: edges stay and corners round off"
assert filled(4.5 + 1.45, 1.45) and filled(4.5 - 1.45, -1.45), "edgeAndCorner keeps the corners"
print("M02_subdiv_boundary OK")
