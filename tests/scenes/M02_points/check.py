# hython check: point radii (half the width) from the silhouettes. 16 px/unit.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[3] > 0.5

checks = [
    (-3.4, 0, True), (-2.4, 0, False), (-3, 0.6, False),
    (0.9, 0, True), (1.15, 0, False), (0, 0.9, True),
    (3.2, 0, True), (3.4, 0, False),
    (-1.5, 0, False), (1.5, 0, False),
]
for x, y, expected in checks:
    got = filled(x, y)
    assert got == expected, f"({x}, {y}) filled={got}, expected {expected}"
print("M02_points OK")
