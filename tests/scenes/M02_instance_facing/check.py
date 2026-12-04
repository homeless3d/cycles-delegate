# hython check: camera-facing discs and ribbons under a point instancer face the camera from each
# instance, whatever its rotation. 16 px/unit, 192x128, centre (96, 64). Karma does the same (its discs
# and ribbons come out identical in all three instances); its covered areas are about 10 % larger
# because its alpha spreads over the edge pixels, Cycles' are exact.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def area(cx, cy, half=2.0):
    total = 0.0
    for y in range(128):
        for x in range(192):
            if abs((x + 0.5 - 96) / 16 - cx) < half and abs((64 - y - 0.5) / 16 - cy) < half:
                total += img.getpixel(x, y)[3]
    return total

def filled(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))[3] > 0.5

disc = math.pi * 16 * 16
for name, cx in [("upright disc", -4), ("disc turned about X", 0), ("disc turned about Y", 4)]:
    got = area(cx, 2, 1.5)
    assert abs(got - disc) < 0.06 * disc, f"{name}: area {got:.0f}, expected {disc:.0f}"

ribbon = (3 + math.pi / 4) * 16 * 16  # 3 x 1 units and the two round ends of a linear curve
# the lower end of the third, along Y, is below the image (y < -4)
for name, cx, want in [("upright ribbon", -4, ribbon), ("ribbon turned about X", 0, ribbon), ("ribbon turned about Z", 4, ribbon - math.pi / 8 * 16 * 16)]:
    got = area(cx, -2.5)
    assert abs(got - want) < 0.06 * want, f"{name}: area {got:.0f}, expected {want:.0f}"
# the first two lie along X, the third along Y
assert filled(-4 + 1.2, -2.5) and not filled(-4, -2.5 + 0.8) and filled(0 + 1.2, -2.5) and not filled(0, -2.5 + 0.8)
assert filled(4, -2.5 + 1.2) and filled(4, -2.5 - 1.2) and not filled(4 + 0.8, -2.5)
print("M02_instance_facing OK")
