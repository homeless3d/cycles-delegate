# hython check: kma_volume's modifiers under a dome of 1 at volume limit 6. Boxes of the box VDB (scattering 2 x density,
# albedo 1), 40 px per box: base, extinctionmodifier 1 from level 1, contributionmodifier 0.5 from level 1,
# extinctionmodifier 1 from level 2. Karma lights volumes from its lights (the dome too, constant or not) by next event
# estimation only: the shadow ray has the level of its origin, so the modifier darkens the box, where Cycles' MIS (and its
# constant dome seen only by the scattered rays, one level up) brightened it from 0.83 to 0.92. Core patch 0018 lights
# volumes the way Karma does. Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 1024 samples), mean red over 12 x 12 px:
#   0.870 0.620 0.391 0.680 (512 samples: 0.829 0.572 0.387 0.714)
# Cycles gave 0.817 0.568 0.358 0.638. Compared as the ratio to the plain box within 0.06.
import sys
import OpenImageIO as oiio

KARMA = [0.870, 0.620, 0.391, 0.680]
NAMES = ["base", "m1", "c05", "m1s2"]

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (160, 40)
values = []
for i in range(len(NAMES)):
    cx = 40 * i + 20
    pix = [img.getpixel(x, y)[0] for y in range(14, 26) for x in range(cx - 6, cx + 6)]
    values.append(sum(pix) / len(pix))
assert abs(values[0] - KARMA[0]) <= 0.1 * KARMA[0], ("base", values[0], KARMA[0], values)
for i in range(1, len(NAMES)):
    got, want = values[i] / values[0], KARMA[i] / KARMA[0]
    assert abs(got - want) <= 0.06, (NAMES[i], round(got, 3), round(want, 3), values)
# the extinction modifier darkens under a dome, as in Karma (it brightened before)
assert values[1] < 0.8 * values[0] and values[3] < 0.85 * values[0], values
print("M05_modifiers_dome OK")
