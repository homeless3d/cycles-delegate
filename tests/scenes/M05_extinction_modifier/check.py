# hython check: kma_volume's extinctionmodifier and the pyro shader's Extinction Falloff (which feeds it). Boxes of the box VDB
# (1.9 units, scattering 2 x density, albedo 1) lit by a normalized distant light, volume limit 2, 40 px per box:
#   base, m = 0.5 / 1 / 2 / -0.5 from level 1, m = 1 from level 0 (the camera ray too), pyro smoke (white, density scale 2)
#   with Extinction Falloff 1 from level 1, and the same pyro material with 0.
# The modifier scales the extinction by exp(-m k), k = level - start + 1 (Karma counts a shadow ray at the level of the point
# it leaves). Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 256 samples), mean red over 12 x 12 pixels:
#   0.0806 0.0764 0.0735 0.0582 0.0670 0.0558 0.0704 0.0797
# Cycles gave 0.0783 0.0805 0.0708 0.0556 0.0671 0.0511 0.0703 0.0780. Compared as the ratio to the unmodified box (to leave
# out the 3 % both renderers disagree on the plain box) within 0.09; without the modifier every ratio would be 1.
import sys
import OpenImageIO as oiio

KARMA = [0.0806, 0.0764, 0.0735, 0.0582, 0.0670, 0.0558, 0.0704, 0.0797]
NAMES = ["base", "m05", "m1", "m2", "mneg", "m1s0", "pyro", "pyrobase"]

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (320, 40)
values = []
for i in range(len(NAMES)):
    cx = 40 * i + 20
    pix = [img.getpixel(x, y)[0] for y in range(14, 26) for x in range(cx - 6, cx + 6)]
    values.append(sum(pix) / len(pix))
assert abs(values[0] - KARMA[0]) <= 0.08 * KARMA[0], ("base", values[0], KARMA[0], values)
for i in (1, 2, 3, 4, 5):
    got, want = values[i] / values[0], KARMA[i] / KARMA[0]
    assert abs(got - want) <= 0.09, (NAMES[i], round(got, 3), round(want, 3), values)
got, want = values[6] / values[7], KARMA[6] / KARMA[7]
assert abs(got - want) <= 0.09, ("pyro", round(got, 3), round(want, 3), values)
assert abs(values[7] - KARMA[7]) <= 0.08 * KARMA[7], ("pyrobase", values[7], KARMA[7])
# the strong cases must move clearly: an unmapped modifier would leave them at the base value
assert values[3] < 0.8 * values[0] and values[5] < 0.75 * values[0], values
print("M05_extinction_modifier OK")
