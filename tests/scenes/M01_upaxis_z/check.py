# hython check (Z-up stage): triangle covers the upper-middle of the frame; the rest is transparent (the dome light is not visible to the camera, as in Karma).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (64, 64)

def px(x, y):
    return img.getpixel(x, y)  # (0, 0) is the top-left pixel

inside = px(32, 16)
assert inside[3] == 1.0 and inside[0] > 0.0, f"triangle missing at top centre: {inside}"
# Karma's default surface without a displayColor under a 0.5 dome: 0.216 in Karma 22 (0.4 x white x 0.5 plus its gloss)
assert abs(inside[0] - 0.216) < 0.02, f"unexpected shading (Karma 22: 0.216): {inside}"
assert px(32, 48)[3] == 0.0, "lower half must be empty (image flipped?)"
assert px(10, 16)[3] == 0.0, "pixel left of the triangle must be empty"
assert px(54, 16)[3] == 0.0, "pixel right of the triangle must be empty"
print("M01_upaxis_z OK", inside)
