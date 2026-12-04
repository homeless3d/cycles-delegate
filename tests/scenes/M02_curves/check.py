# hython check: curve coverage. 16 px/unit, centre of the image is the origin.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[3] > 0.5

checks = [
    ("linear",   [(-4.75, 1, True), (-4, 0.25, True), (-5, 0, False)]),
    # arch peaks at (-1, 1): 0.125 p0 + 0.375 p1 + 0.375 p2 + 0.125 p3 at t = 0.5
    ("bezier",   [(-1, 1, True), (-1, 0, False), (-2.5, -0.4, True)]),
    # catmullRom spans p1..p2 only, bspline spans (p0+4p1+p2)/6 .. (p1+4p2+p3)/6
    ("catmull",  [(-3, -1.5, True), (-5, -1.5, False), (-1, -1.5, False)]),
    ("bspline",  [(2.5, -1.5, True), (1.3, -1.5, False), (3.7, -1.5, False)]),
    ("tapered",  [(1.7, 0.5, True), (1.7, 0.75, False), (5.3, 0.8, True)]),
]
for name, tests in checks:
    for x, y, expected in tests:
        got = filled(x, y)
        assert got == expected, f"{name}: ({x}, {y}) filled={got}, expected {expected}"
print("M02_curves OK")
