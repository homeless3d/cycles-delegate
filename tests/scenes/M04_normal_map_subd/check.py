# hython check: tangent-space normal maps under a distant light from +X at 45 degrees. Values measured
# with Karma: flat 0.076, tilted towards the light 0.107 (x sqrt(2)), tilted away 0.0.
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import silhouette

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(x):
    return img.getpixel(int(96 + x * 16), 32)[0]

flat, towards, away = at(-4), at(0), at(4)
assert abs(flat - 0.076) < 0.008, f"flat: {flat}"
assert abs(towards - 0.107) < 0.01, f"tilted towards the light: {towards}"
assert away < 0.01, f"tilted away from the light: {away}"
# Silhouette against Karma 22: Catmull-Clark quads keep their corners (USD's edgeAndCorner boundary rule), they are not rounded off
silhouette.check_areas(img, (-4, 0, 4), [1656, 1664, 1645])
for cx in (-4, 0, 4):
    silhouette.check_corners(img, cx, 1.5, 1.0)
print("M04_normal_map_subd OK")
