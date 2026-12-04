# hython check: the texture is red on its left half. Seen from the lit plane (looking up at the
# light) the red half ends up on the right of the image, as in Karma (blue-dominant left pixel,
# red-dominant right pixel).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
left = img.getpixel(8, 16)
right = img.getpixel(24, 16)
assert left[2] > 2 * left[0], f"left pixel should be blue-dominant: {left}"
assert right[0] > 2 * right[2], f"right pixel should be red-dominant: {right}"
print("M03_rect_texture OK")
