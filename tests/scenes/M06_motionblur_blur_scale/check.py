# hython check: motion:blurScale 0.5 (see scene.usda), row by row against Karma 22's coverage profiles; then Cycles' own way
# (cycles:motion_blur_karma off), which halves velocity blur too.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
if not blurrows.check_karma(HERE, img, {4: "deform", 2: "xform", 0: "velocity", -2: "points", -4: "curve"}):
    for y in (4, 2, 0, -2, -4):  # x -2 .. 2 with the half width: px 150 .. 249
        lo, hi = blurrows.extent(blurrows.profiles(img)[y])
        assert abs(lo - 151) <= 2 and abs(hi - 248) <= 2, f"row {y} sweeps {lo}..{hi}, half its motion is 151..248"
    own, _, _ = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2)
    lo, hi = blurrows.extent(blurrows.profiles(own)[0])  # x -1 .. 1: px 170 .. 229
    assert abs(lo - 170) <= 2 and abs(hi - 229) <= 2, f"Cycles' way: the halved velocity blur sweeps {lo}..{hi}, expected 170..229"
print("M06_motionblur_blur_scale OK")
