# hython check: 96x48 perspective frame, triangle top-centre (~6.7 px half width at row 12).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 48)
px = img.getpixel
assert px(48, 12)[3] == 1.0, f"triangle missing: {px(48, 12)}"
assert px(38, 12)[3] == 0.0 and px(58, 12)[3] == 0.0, "triangle wider than expected"
assert px(48, 36)[3] == 0.0, "lower half must be empty"
print("M01_camera_persp OK")
