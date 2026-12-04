# hython check: silhouettes of the three instances.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[3] == 1.0

checks = [
    ("plain",   [(-4, 0, True), (-4.4, 0.4, True), (-3.3, 0, False), (-4, 0.7, False)]),
    ("scaled",  [(0, 0, True), (0.9, 0.4, True), (1.2, 0, False), (0, 0.7, False)]),
    ("rotated", [(4, 0, True), (4.6, 0, True), (4.45, 0.45, False), (4, 0.6, True)]),
    ("between", [(-2, 0, False), (2, 0, False)]),
]
for name, tests in checks:
    for x, y, expected in tests:
        got = filled(x, y)
        assert got == expected, f"{name}: ({x}, {y}) filled={got}, expected {expected}"
print("M02_instancer OK")
