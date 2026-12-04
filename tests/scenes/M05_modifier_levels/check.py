# hython check: kma_volume's modifiers per scattering level. Boxes of the box VDB (1.9 units, scattering 2 x density,
# albedo 1) under the normalized distant light of M05_extinction_modifier, volume limit 2, all modifiers from level 1,
# 40 px per box: base, contributionmodifier 0.5 / 1.5 / 2, extinctionmodifier 1 as a constant, the same linked to the
# density field (1 inside the box, but not a constant for the delegate), and linked to a gradient 0 -> 2 across x
# (left and right halves). Karma scales the albedo of every scattering from the start level on by c, so the light scattered
# at level k carries c^k (values above 1 brighten); the delegate's former albedo of c^k at each level compounded to
# c^(k(k+1)/2) (0.34 for 0.5 under a dome, Karma 0.44). Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 1024
# samples), mean red over 12 x 12 px (6 x 12 for the halves):
#   0.0775 0.0575 0.1130 0.1487 0.0778 0.0734 | 0.0801 0.0692
# Cycles gave 0.0783 0.0544 0.1121 0.1546 0.0753 0.0725 | 0.0769 0.0657. Compared as the ratio to the plain box within 0.09
# (as M05_extinction_modifier); Karma's constant m = 1 sits at 1.00 here and 0.91 in M05_extinction_modifier, its noise.
import sys
import OpenImageIO as oiio

KARMA = [0.0775, 0.0575, 0.1130, 0.1487, 0.0778, 0.0734, 0.0801, 0.0692]
NAMES = ["base", "c05", "c15", "c2", "m1", "m1link", "mgrad left", "mgrad right"]

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (280, 40)


def mean(cx, half=6, width=12):
    pix = [img.getpixel(x, y)[0] for y in range(14, 26) for x in range(cx - half, cx - half + width)]
    return sum(pix) / len(pix)


values = [mean(40 * i + 20) for i in range(6)] + [mean(258, 6, 6), mean(262, 0, 6)]
assert abs(values[0] - KARMA[0]) <= 0.08 * KARMA[0], ("base", values[0], KARMA[0], values)
for i in range(1, len(NAMES)):
    got, want = values[i] / values[0], KARMA[i] / KARMA[0]
    assert abs(got - want) <= 0.09, (NAMES[i], round(got, 3), round(want, 3), values)
# contribution above 1 brightens, and not compounded: c = 2 at volume limit 2 is about 2x, not 2.9x
assert 1.7 < values[3] / values[0] < 2.2, values
# the linked modifier acts (an unmapped one would leave the box at the base value) and the gradient darkens the right half
assert values[5] < 0.97 * values[0] and values[7] < 0.92 * values[6], values
print("M05_modifier_levels OK")
