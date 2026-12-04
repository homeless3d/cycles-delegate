# hython check: the render settings' camera is the one rendered, with the right orientation. The
# quad (z in [-2, 0], y in [0, 2]) fills the upper right quarter of the 64x64 side view (16 px per
# unit; a camera looking down -X has -Z on the right of the image). Karma H21 renders the same.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (64, 64)
alpha = lambda x, y: img.getpixel(x, y)[3]
assert alpha(48, 16) == 1.0 and alpha(33, 1) == 1.0 and alpha(62, 30) == 1.0, "quad missing from the side view"
assert alpha(16, 16) == 0.0 and alpha(48, 48) == 0.0 and alpha(16, 48) == 0.0, "quad in the wrong place"
print("M06_multi_camera OK")
