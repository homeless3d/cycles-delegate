# hython check: per-subset materials under ambient 0.5. 16 px/unit; red/green/blue diffuse -> 0.5 in
# that channel only.
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import silhouette

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(x):
    return img.getpixel(int(96 + x * 16), 32)[:3]

def dominant(x, channel, name):
    px = at(x)
    others = [v for i, v in enumerate(px) if i != channel]
    assert abs(px[channel] - 0.5) < 0.06 and max(others) < 0.05, f"{name}: {px}"

for label, centre, faces in (("plain", -4.5, (0, 1, 2)), ("catmull", 0.0, (0, 2)), ("loop", 4.5, (0, 2))):
    dominant(centre - 1.0 if len(faces) == 3 else centre - 0.5, 0, f"{label} left (red)")
    dominant(centre + 1.0 if len(faces) == 3 else centre + 0.5, 1, f"{label} right (green)")
dominant(-4.5, 2, "plain middle (mesh material, blue)")
# Silhouettes against Karma 22: none, Catmull-Clark (open surface, corners kept) and Loop (not refined, as in Karma)
silhouette.check_areas(img, (-4.5, 0, 4.5), [1647, 1122, 1133])
silhouette.check_corners(img, -4.5, 1.5, 1.0)
silhouette.check_corners(img, 0, 1.0, 1.0)
silhouette.check_corners(img, 4.5, 1.0, 1.0)
print("M04_geom_subsets OK")
