# hython check: Points rendered as discs. 16 px/unit, 192x128, centre (96, 64). Points of width 2:
# top row point_style 0 (camera-facing disc), 1 (sphere), unset (sphere); bottom row point_style 2
# with normals facing the camera, tilted 60 degrees and edge on.
# Karma draws the same shapes with the same flat/sphere shading difference. Its covered area is about
# 10 % larger than the exact one (880 px against pi * 16^2 = 804, 464 against 402 for the tilted disc)
# because its alpha spreads over the edge pixels; Cycles' is exact, so the expectations are analytic.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def area(cx, cy):
    total = 0.0
    for y in range(128):
        for x in range(192):
            if abs((x + 0.5 - 96) / 16 - cx) < 1.5 and abs((64 - y - 0.5) / 16 - cy) < 1.5:
                total += img.getpixel(x, y)[3]
    return total

def lum(x, y):
    p = img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))
    return p[1] / p[3] if p[3] > 0.5 else None

full = math.pi * 16 * 16
for name, cx, cy, want in [("disc", -4, 2, full), ("sphere", 0, 2, full), ("default", 4, 2, full),
                           ("oriented facing", -4, -2, full), ("oriented 60 deg", 0, -2, full * 0.5),
                           ("oriented edge on", 4, -2, 0)]:
    got = area(cx, cy)
    assert abs(got - want) < 0.06 * full, f"{name}: covered area {got:.0f} px, expected {want:.0f}"

# a disc is flat shaded, a sphere darkens towards its rim (n.z = 0.6 at 0.8 of the radius)
for name, cx, cy in [("disc", -4, 2), ("oriented facing", -4, -2)]:
    ratio = lum(cx + 0.8, cy) / lum(cx, cy)
    assert abs(ratio - 1) < 0.03, f"{name} is not flat: rim/centre {ratio:.3f}"
for name, cx, cy in [("sphere", 0, 2), ("default", 4, 2)]:
    ratio = lum(cx + 0.8, cy) / lum(cx, cy)
    assert 0.5 < ratio < 0.72, f"{name} should be a sphere: rim/centre {ratio:.3f}"

# the tilted disc is an ellipse with semi-axes 0.5 (x) and 1 (y)
assert lum(0.4, -2) is not None and lum(-0.4, -2) is not None and lum(0.65, -2) is None
assert lum(0, -2.9) is not None and lum(0, -3.15) is None
print("M02_point_discs OK")
