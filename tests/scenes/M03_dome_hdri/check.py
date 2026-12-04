# hython check: lat-long environment orientation, against Karma. A sphere under a dome whose image
# is red on the left half and blue on the right; the pixel facing -X is blue, +X red, +Z purple.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (64, 64)

# pixel -> Karma's value (sphere radius 2 spans 21 px around the centre)
for (x, y), want in (((32, 32), (0.2447, 0.0, 0.2063)),
                     ((50, 32), (0.4502, 0.0, 0.0069)),
                     ((14, 32), (0.0171, 0.0, 0.4829))):
    got = img.getpixel(x, y)[:3]
    assert all(abs(g - w) < 0.06 for g, w in zip(got, want)), f"pixel ({x}, {y}): got {got}, Karma {want}"
print("M03_dome_hdri OK")
