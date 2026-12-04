# hython check: the default subdivision scheme, against Karma 22 (Karma 21 gives the same areas). A cube with an unauthored
# subdivisionScheme, with an authored catmullClark and with a displayColor is subdivided (rounded: about 40 % of the area of the
# cube drawn with "none" or "bilinear"), as in Karma.
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import silhouette

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (256, 64)

CENTRES = (-6.4, -3.2, 0, 3.2, 6.4)
KARMA_AREAS = [651, 661, 1757, 1760, 650]  # alpha sums in a 48 px window per cube
silhouette.check_areas(img, CENTRES, KARMA_AREAS, half=24)
areas = [silhouette.area(img, cx, 24) for cx in CENTRES]
assert abs(areas[0] - areas[1]) < 0.02 * areas[1] and abs(areas[4] - areas[1]) < 0.02 * areas[1], f"unauthored / displayColor are not subdivided like catmullClark: {areas}"
assert areas[0] < 0.5 * areas[2] and abs(areas[2] - areas[3]) < 0.02 * areas[2], f"none / bilinear / subdivided areas: {areas}"
print("M02_subdiv_default OK")
