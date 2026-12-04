# hython check: Cone, Cylinder and Capsule prims are drawn as Karma draws them, UsdImaging's meshes for them refined as Catmull-Clark
# surfaces (smaller than the exact shapes: an end-on cylinder covers 0.876 of the disc of the radius, the exact one all of it).
# Colour and alpha against Karma 22 (karma.json, recorded with RENDERER=BRAY_HdKarma tests/run_test.sh M02_implicit_shapes /opt/hfs22.0; Cycles on 21 matches
# Karma 21's own render of this scene to the same 0.0001):
# top row axis Y turned (35, 20, 0) degrees, bottom row axis Z seen end on.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

ref = karmaref.Reference(HERE, block=16, mean=0.003, largest=0.03)
img = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert img.shape[:2] == (256, 384), img.shape
alpha = img[..., 3]
if not ref.recording:
    # the end-on discs: 0.876 of pi, not pi
    for i, name in enumerate(("cone", "cylinder", "capsule")):
        area = alpha[128:, i * 128:(i + 1) * 128].sum() / 32 ** 2
        print(name, "end-on area", round(area, 3))
        assert abs(area - 2.75) < 0.05, (name, area)
ref.check("color", img[..., :4])
ref.finish()
print("M02_implicit_shapes OK")
