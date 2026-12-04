# hython check: silhouettes of the six implicit surfaces. 192x128 px for a 12x8 unit window
# (16 px/unit), cells centred at (+-4, +-2). Offsets are in units from each cell centre.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def filled(cx, cy, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(64 - (cy + dy) * 16))[3] == 1.0

checks = [
    # name, cell, [(dx, dy, expected filled)]
    ("sphere",   (-4,  2), [(0, 0, True), (1.3, 1.3, False), (1.3, 0, True)]),
    ("cube",     ( 0,  2), [(0, 0, True), (1.3, 1.3, True), (1.7, 0, False)]),
    ("cone",     ( 4,  2), [(0, 0, True), (-1.2, -1.4, True), (-1.2, 1.4, False)]),
    ("cylinder", (-4, -2), [(0, 0, True), (1.2, 1.2, True), (1.7, 0, False)]),
    ("capsule",  ( 0, -2), [(0, 1.4, True), (0.6, 1.4, False), (1.0, 0, False)]),
    ("plane",    ( 4, -2), [(0, 0, True), (1.4, 1.4, True), (1.7, 0, False)]),
]
for name, (cx, cy), tests in checks:
    for dx, dy, expected in tests:
        got = filled(cx, cy, dx, dy)
        assert got == expected, f"{name}: offset ({dx}, {dy}) filled={got}, expected {expected}"
print("M02_implicit OK")
