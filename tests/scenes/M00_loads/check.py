# hython check: the delegate loads in husk and renders an empty scene (transparent background).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
spec = img.spec()
assert (spec.width, spec.height) == (64, 64), (spec.width, spec.height)
px = img.getpixel(32, 32)
assert px == (0.0, 0.0, 0.0, 0.0), px
print("M00_loads OK", px)
