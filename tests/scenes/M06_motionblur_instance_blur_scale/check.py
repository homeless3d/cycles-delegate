# hython check: a PointInstancer's own motion:blurScale 0.5 (see scene.usda), row by row against Karma 22's coverage profiles. Houdini 22's
# UsdImaging hands the attribute of an instancer with the MotionAPI to render delegates, and Karma 22 reads it only then (without the API it
# ignores it). Without the scale the positions row would sweep x -2 .. 2 (px 150 .. 249); with it -1 .. 1 (the unit square included,
# px 170 .. 229). Houdini 21's UsdImaging does not hand it over, and its scene index has no UsdPrim to read it from (the prim origin holds
# the scene path only): there the positions row keeps its full blur, a known gap of Houdini 21, and only the velocities are compared.
# Houdini 21's own Karma does the same (measured 2026-11-12: its positions row sweeps px 152 .. 248, the full blur).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import hou
import OpenImageIO as oiio
import blurrows

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
houdini21 = hou.applicationVersion()[0] < 22
if not blurrows.check_karma(HERE, img, {0: "velocity"} if houdini21 else {2: "positions", 0: "velocity"}):
    lo, hi = blurrows.extent(blurrows.profiles(img)[2])
    if houdini21:
        print(f"Houdini 21: the positions row sweeps {lo}..{hi} (the instancer's motion:blurScale does not reach the delegate)")
        assert abs(lo - 150) <= 3 and abs(hi - 249) <= 3, (lo, hi)
    else:
        assert abs(lo - 170) <= 2 and abs(hi - 229) <= 2, f"the positions row sweeps {lo}..{hi}, expected 170..229 with the scale"
print("M06_motionblur_instance_blur_scale OK")
