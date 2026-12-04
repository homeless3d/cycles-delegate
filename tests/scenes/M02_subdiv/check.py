# hython check: silhouettes. 16 px/unit, cells centred at x = -4.5, -1.5, 1.5, 4.5 (y = 0).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(cx, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(32 - dy * 16))[3] == 1.0

checks = [
    ("none cube",    -4.5, [(0, 0, True), (0.9, 0.9, True)]),
    ("subdiv cube",  -1.5, [(0, 0, True), (0.5, 0, True), (0.9, 0.9, False)]),
    ("creased cube",  1.5, [(0, 0, True), (0.9, 0.9, True)]),
    ("hole plane",    4.5, [(-0.5, 0, True), (0.5, 0, False)]),
]
for name, cx, tests in checks:
    for dx, dy, expected in tests:
        got = filled(cx, dx, dy)
        assert got == expected, f"{name}: offset ({dx}, {dy}) filled={got}, expected {expected}"
print("M02_subdiv OK")
