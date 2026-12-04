# hython check: the boxes of M05_modifiers_dome (scattering 2 x density, albedo 1) lit only by emissive geometry, a sphere of
# radius 50 around everything with emission 1 that is not a light, volume limit 1, 40 px per box: base, extinctionmodifier 1
# from level 1, contributionmodifier 0.5 from level 1, extinctionmodifier 1 from level 2. Karma's volumes see emissive
# geometry only through the rays they scatter while they may still scatter (with the default volume limit 0 they are not
# lit by it at all), so the extinction modifier brightens the box: the scattered rays escape more easily. Cycles' MIS also
# sampled the sphere from the scattering points, with the shadow ray's level, and darkened it (0.875 -> 0.815 at limit 6).
# Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 1024 samples), mean red over 12 x 12 px:
#   0.260 0.458 0.248 0.257 (512 samples: 0.286 0.503 0.239 0.264: Karma is noisy here, its base too, so each box is
# compared with Karma's value, within 15 %). Cycles gave 0.256 0.500 0.248 0.253.
import sys
import OpenImageIO as oiio

KARMA = [0.260, 0.458, 0.248, 0.257]
NAMES = ["base", "m1", "c05", "m1s2"]

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (160, 40)
values = []
for i in range(len(NAMES)):
    cx = 40 * i + 20
    pix = [img.getpixel(x, y)[0] for y in range(14, 26) for x in range(cx - 6, cx + 6)]
    values.append(sum(pix) / len(pix))
for i in range(len(NAMES)):
    assert abs(values[i] - KARMA[i]) <= 0.15 * KARMA[i], (NAMES[i], round(values[i], 3), KARMA[i], values)
assert values[1] > 1.4 * values[0], ("the extinction modifier brightens", values)
print("M05_volume_emissive_geometry OK")
