# hython check: karma:light:renderlightgeo shows the light to the camera. A 1x1 rect light (2x2 px)
# facing the camera with intensity 7: Karma's pixels hold the radiance, 7.0, over the plane behind it,
# which gets no light from it.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
for x, y in ((15, 15), (16, 16), (15, 16), (16, 15)):
    got = img.getpixel(x, y)[:3]
    assert all(abs(g - 7.0) <= 0.05 * 7.0 for g in got), f"pixel ({x}, {y}): got {got}, Karma 7.0"
for x, y in ((12, 12), (16, 20), (2, 2)):
    assert img.getpixel(x, y)[0] < 0.01, f"pixel ({x}, {y}) should be dark: {img.getpixel(x, y)}"
print("M03_light_visible OK")
