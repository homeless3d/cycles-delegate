# hython check: camera motion blur. The camera slides 3 units per frame (x = 3, 0, -3 at frames 1,
# 2, 3) with the shutter open for one frame centred on frame 2, so the static 1 x 1 square at
# (0, 2.5) sweeps across the image as x = -1.5 .. 1.5: coverage 1/3 over x in [-1, 1] ramping to
# 0 at x = +-2. 192x96 px, 16 px per unit, centre (96, 48), square on row 8.
import os
import sys
import OpenImageIO as oiio
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import motion_common

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)
motion_common.check_extent("M06_motionblur_camera", img, 8, (64, 128))  # Karma 22 (and 21), alpha saturated to 1
for px, expected in ((96, 1 / 3), (84, 1 / 3), (108, 1 / 3), (72, 1 / 6), (120, 1 / 6), (56, 0.0), (136, 0.0)):
    got = img.getpixel(px, 8)[3]
    assert abs(got - expected) <= 0.06, f"alpha at x px {px} is {got:.3f}, expected {expected:.3f}"
print("M06_motionblur_camera OK")
