# hython check: zoom blur of a camera whose focal length is animated (see scene.usda), the middle row against Karma 22's coverage
# profile; and the squares blur at all (a sharp square is 20 px wide at the frame's focal length).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
if not blurrows.check_karma(HERE, img, {0: "zoom"}):
    lo, hi = blurrows.extent(blurrows.profiles(img)[0])
    assert lo < 135 and hi > 340, f"the zoom sweeps {lo}..{hi}: not blurred"
print("M06_motionblur_camera_zoom OK")
