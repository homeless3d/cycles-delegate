# hython check: a rect light turned away from two planes, two sided (Single Sided off) and with shadow:color, linked to the left plane
# only. Cycles carries the back side and the shadow-colour share on helper lights; they follow the light linking of their light,
# so the right plane stays dark. Karma 22: left (48, 32) = 0.4107, right (144, 32) = 0.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
left, right = img.getpixel(48, 32)[0], img.getpixel(144, 32)[0]
assert abs(left - 0.4107) <= 0.06 * 0.4107, f"left plane {left:.4f}, Karma 0.4107"
assert right < 0.001, f"right plane {right:.4f}: a helper light is not linked"
print("M03_light_linking_helpers OK")
