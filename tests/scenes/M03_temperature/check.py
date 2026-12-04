# hython check: 3000 K sphere light, centre pixel. Expected values measured with Karma.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
got = img.getpixel(16, 16)[:3]
want = (1.3528, 0.6483, 0.2073)
assert all(abs(g - w) <= 0.07 * w for g, w in zip(got, want)), f"got {got}, Karma {want}"
print("M03_temperature OK")
