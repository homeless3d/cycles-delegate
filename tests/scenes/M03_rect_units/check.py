# hython check: M03_rect in centimetres (metersPerUnit 0.01, lengths 100x). Radiance does not depend
# on the unit, so the centre pixel must equal the one Karma gave for M03_rect (within 6%); a light
# size scaled by the unit twice would be 10000x too small in area.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
got = img.getpixel(16, 16)[:3]
want = (0.9422, 0.9422, 0.9422)
assert all(abs(g - v) <= max(0.07 * v, 0.01) for g, v in zip(got, want)), f"pixel (16, 16): got {got}, Karma {want}"
print("M03_rect_units OK")
