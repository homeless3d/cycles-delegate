# hython check: orthographic window 4x4 units; triangle half width at y=0.9 is 0.5 units = 8 px.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (64, 64)
px = img.getpixel
assert px(32, 18)[3] == 1.0, f"triangle missing: {px(32, 18)}"
assert px(20, 18)[3] == 0.0 and px(44, 18)[3] == 0.0, "triangle wider than expected"
assert px(32, 48)[3] == 0.0, "lower half must be empty"
print("M01_camera_ortho OK")
