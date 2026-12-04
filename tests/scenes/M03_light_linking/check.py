# hython check: the left plane gets both lights, the right one only the unlinked light.
# Expected values measured with Karma on this scene.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

for x, want in ((48, 0.0202), (144, 0.0103)):
    got = img.getpixel(x, 32)[0]
    assert abs(got - want) <= 0.08 * want, f"pixel x={x}: got {got}, Karma {want}"
print("M03_light_linking OK")
