# hython check: point instancer blur as Karma 22 makes it (see scene.usda), row by row against Karma's coverage profiles; then
# Cycles' own way (cycles:motion_blur_karma off), where the instances follow the stage's samples.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
if not blurrows.check_karma(HERE, img, {4: "stage_path", 2: "velocity", 0: "accel", -2: "accel_5", -4: "spin"}):
    own, _, _ = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2)
    lo, hi = blurrows.extent(blurrows.profiles(own)[4])  # 0 -> 4 -> 0: px 190 .. 289
    assert abs(lo - 190) <= 2 and abs(hi - 289) <= 2, f"Cycles' way: the stage's path sweeps {lo}..{hi}, expected 190..289"
print("M06_motionblur_instance_karma OK")
