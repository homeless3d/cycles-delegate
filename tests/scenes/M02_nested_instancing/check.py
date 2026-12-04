# hython check: cubes at x = -3.5, -2.5 (size 0.6) and, doubled in size and spacing, 2, 4 (size 1.2).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[3] == 1.0

checks = [
    (-3.5, 0, True), (-2.5, 0, True), (-3, 0, False), (-3.5, 0.5, False),
    (2, 0, True), (4, 0, True), (3, 0, False), (2, 0.5, True), (2, 0.8, False),
    (0, 0, False),
]
for x, y, expected in checks:
    got = filled(x, y)
    assert got == expected, f"({x}, {y}) filled={got}, expected {expected}"
print("M02_nested_instancing OK")
