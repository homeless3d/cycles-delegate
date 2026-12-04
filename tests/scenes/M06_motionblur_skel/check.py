# hython check: deformation blur of a skinned mesh (UsdSkel, see scene.usda). The upper half of the bar turns about the joint at
# (0, 2) from +30 to -30 degrees over the shutter (UsdSkel interpolates the joint's rotation spherically: the angle is linear in
# time). The alpha of pixels around the joint is compared with the analytic coverage: the fraction of the shutter during which
# the turning half covers the pixel's centre. Before the skinning was sampled over the shutter, the bar stood still at the frame
# (alpha 0 off its vertical, 1 on it).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)


def coverage(x, y, steps=2000):
    hit = 0
    for i in range(steps):
        phi = math.radians(30 - 60 * (i + 0.5) / steps)  # the bar's angle, counter-clockwise from vertical
        # the point in the frame of the turning half (rotated back by phi about the joint)
        dx, dy = x, y - 2
        xr = dx * math.cos(-phi) - dy * math.sin(-phi)
        yr = dx * math.sin(-phi) + dy * math.cos(-phi)
        hit += abs(xr) <= 0.25 and 0 <= yr <= 2
    return hit / steps


worst = 0.0
for r in (1.0, 1.5):
    for deg in (-35, -20, -10, 0, 10, 20, 35):
        px = int(96 + 16 * r * math.sin(math.radians(deg)))
        py = int(48 - 16 * r * math.cos(math.radians(deg)))
        x, y = (px + 0.5 - 96) / 16, 2 + (48 - py - 0.5) / 16  # the centre of that pixel
        got, want = img.getpixel(px, py)[3], coverage(x, y)
        worst = max(worst, abs(got - want))
        assert abs(got - want) < 0.1, f"pixel ({px}, {py}), {deg} degrees at r={r}: alpha {got:.3f}, expected {want:.3f}"
# the lower half is bound to the root joint, which does not move: sharp
for py in (60, 70):
    assert img.getpixel(96, py)[3] > 0.97 and img.getpixel(91, py)[3] < 0.03, f"lower half at row {py}"
print(f"M06_motionblur_skel OK (worst {worst:.3f})")
