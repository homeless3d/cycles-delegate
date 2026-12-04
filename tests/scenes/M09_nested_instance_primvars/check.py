# hython check: per-instance primvars through nested point instancers. Each group is an outer instancer of two instances (x = -3 and 3) whose
# prototype is an inner instancer of three (x = -1.5, 0, 1.5 inside the outer instance); 16 px per unit, 192 x 128, dome 1, so the pixel is
# the value read by the material (the nearest instancer that has the primvar wins; an outer value is repeated for the inner instances):
#   y = 2.5   `myval` 0.2, 0.8 on the outer only: 0.2 on the left three, 0.8 on the right three
#   y = 0.5   `myval` on both, inner 0.4, 0.55, 0.7: the inner values in both outer instances
#   y = -1.5  outer `myval` 0.2, 0.8 and an inner `displayColor` (the material is bound, so only `myval` shows)
# The values are analytic; Karma 22 (Karma 21 within noise) gives the same region means for all three rows: 0.2 / 0.8,
# 0.40 / 0.53 / 0.69 (inner values win) and 0.2 / 0.8.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def gray(x, y):
    r, g, b, a = img.getpixel(int(96 + x * 16), int(64 - y * 16))
    assert a > 0.99 and abs(r - g) < 0.01 and abs(g - b) < 0.01, f"({x}, {y}): {(r, g, b, a)}"
    return r


def check(y, values):
    for k, want in enumerate(values):
        x = (-3 if k < 3 else 3) + (-1.5, 0, 1.5)[k % 3]
        got = gray(x, y)
        assert abs(got - want) < 0.03, f"y={y}, instance {k} (x={x}): {got:.3f}, expected {want}"


check(2.5, [0.2] * 3 + [0.8] * 3)
check(0.5, [0.4, 0.55, 0.7] * 2)
check(-1.5, [0.2] * 3 + [0.8] * 3)
# the squares are 0.9 wide
for y in (2.5, 0.5, -1.5):
    assert img.getpixel(int(96 - 4.5 * 16 + 0.3 * 16), int(64 - y * 16))[3] > 0.99 and img.getpixel(int(96 - 4.5 * 16 + 0.7 * 16), int(64 - y * 16))[3] < 0.01
print("M09_nested_instance_primvars OK")
