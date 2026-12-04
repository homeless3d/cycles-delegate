# hython check: samples at uneven times and point widths (see scene.usda), row by row against Karma 22's coverage profiles.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
blurrows.check_karma(HERE, img, {4: "uneven", 2: "inside", 0: "uneven_xform", -2: "widths", -4: "widths_moving"})
print("M06_motionblur_sample_times OK")
