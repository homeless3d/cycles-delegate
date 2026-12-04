# hython check: transform motion blur over a shutter of one frame centred on frame 2.
# Analytic (Karma H21 gives the same swept range): 192x96 px, 16 px per unit, centre (96, 48).
#  - slider: a 1 unit square moving from x=-1.5 to 1.5 during the shutter has coverage 1/3 over
#    x in [-1, 1] and ramps to 0 at x = +-2.
#  - spinner: a 6 x 0.5 bar turning from -30 to +30 degrees around (0, -1). A point at radius 2.5 is
#    inside the bar while the bar's angle is within asin-ish +-5.7 degrees of the point's angle,
#    i.e. 11.4 / 60 = 0.19 of the shutter for angles inside the sweep, 0 outside it. The centre is
#    always covered.
import math
import os
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def alpha(x, y, radius=1):
    values = [img.getpixel(x + i, y + j)[3] for i in range(-radius, radius + 1) for j in range(-radius, radius + 1)]
    return sum(values) / len(values)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import motion_common
motion_common.check_extent("M06_motionblur_xform slider", img, 8, (64, 128))  # Karma 22 (and 21), alpha saturated to 1
motion_common.check_extent("M06_motionblur_xform spinner", img, 64, (47, 144))

row = 48 - 40  # slider centre y = 2.5
for px, expected in ((96, 1 / 3), (84, 1 / 3), (108, 1 / 3), (72, 1 / 6), (120, 1 / 6), (56, 0.0), (136, 0.0)):
    got = alpha(px, row, 0)
    assert abs(got - expected) <= 0.06, f"slider alpha at x px {px} is {got:.3f}, expected {expected:.3f}"

def spinner(angle, radius=2.5):
    t = math.radians(angle)
    return alpha(round(96 + 16 * radius * math.cos(t)), round(64 - 16 * radius * math.sin(t)))

assert alpha(96, 64) > 0.95, "the spinner's centre must stay covered"
for angle in (0, 15, -15, 180, 195):
    assert abs(spinner(angle) - 0.19) <= 0.08, f"spinner alpha at {angle} deg is {spinner(angle):.3f}, expected ~0.19"
for angle in (50, -50, 90, 130):
    assert spinner(angle) <= 0.03, f"spinner leaks at {angle} deg: {spinner(angle):.3f}"
print("M06_motionblur_xform OK")
