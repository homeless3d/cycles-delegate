# hython check: deformation blur of NURBS curves and patches (see scene.usda), row by row against Karma 22's coverage profiles,
# on the CPU and on every GPU backend.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows
import curveblur

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
if not blurrows.check_karma(HERE, img, {4: "curve_samples", 2: "curve_accel", 0: "patch_samples", -2: "patch_velocity",
                                        -4: "patch_accel"}):
    curveblur.check_gpu("M06_motionblur_nurbs", HERE, sys.argv[1], 2)
print("M06_motionblur_nurbs OK")
