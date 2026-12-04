# hython check: USD native instancing (instanceable prims referencing prototypes, including a
# prototype that contains instances). 16 px/unit, 192x128, centre (96, 64). Karma draws the same
# silhouettes (one pixel wider on the right and top edges); colours are the prototypes' displayColor.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def pixel(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))

def filled(x, y):
    return pixel(x, y)[3] > 0.5

def colour(x, y):
    r, g, b, a = pixel(x, y)
    return "red" if r > 2 * g and r > 2 * b else "green" if g > 2 * r and g > 2 * b else "other"

# (name, centre, [(dx, dy, filled)]) for a unit cube, a doubled cube, a cube turned 45 degrees
cases = [
    ("cube", (-4, 2), [(0, 0, True), (0.45, 0.45, True), (0.6, 0, False), (0, 0.6, False)]),
    ("scaled cube", (0, 2), [(0.95, 0.95, True), (-0.95, -0.95, True), (1.15, 0, False), (0, 1.15, False)]),
    ("rotated cube", (4, 2), [(0, 0, True), (0.6, 0, True), (0, -0.6, True), (0.45, 0.45, False), (0.75, 0, False)]),
    ("ball", (-4, -2), [(0, 0, True), (0.4, 0, True), (0, -0.4, True), (0.6, 0, False), (0.4, 0.4, False)]),
    ("scaled ball", (0, -2), [(0, 0, True), (0.65, 0, True), (0.55, 0.55, False), (0.9, 0, False)]),  # 0.75 x 0.921 (Karma's sphere)
    # nested: a unit cube at x = -0.75 and a cube of 1.5 at x = 0.5, both relative to (4, -2)
    ("nested small", (3.25, -2), [(0, 0, True), (0.4, 0.4, True), (-0.65, 0, False)]),
    ("nested big", (4.5, -2), [(0, 0, True), (0.7, 0.7, True), (0.9, 0, False)]),
]
for name, (cx, cy), probes in cases:
    for dx, dy, want in probes:
        assert filled(cx + dx, cy + dy) == want, f"{name}: ({cx + dx}, {cy + dy}) filled={not want}, expected {want}"

for name, (x, y) in [("cube", (-4, 2)), ("scaled cube", (0, 2)), ("rotated cube", (4, 2)),
                     ("nested small", (3.25, -2)), ("nested big", (4.5, -2))]:
    assert colour(x, y) == "red", f"{name} should use the cube prototype's red"
for name, (x, y) in [("ball", (-4, -2)), ("scaled ball", (0, -2))]:
    assert colour(x, y) == "green", f"{name} should use the sphere prototype's green"
# nothing between the instances
assert not filled(-2, 2) and not filled(2, 2) and not filled(-2, -2) and not filled(2, -2)
print("M02_native_instancing OK")
