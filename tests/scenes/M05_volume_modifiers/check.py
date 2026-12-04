# hython check: kma_volume's multiple scattering modifiers, five slabs (box VDB squashed to 0.95 along z, scattering 2 * density,
# albedo 1) under a dome of 1 with volume limit 6. Karma 21 gives the mean red of the slab, over
# 21 x 16 pixels: base 0.820, anisotropy 0.8: 0.871, secondary lobe (mix 0.5, anisotropy 0.8): 0.829, anisotropy 0.8 with a
# backward second lobe: 0.806, contributionmodifier 0.5 from level 1: 0.438 (Karma 22: 0.830, 0.865, 0.802, 0.827, 0.446). The noise of both renderers is about +-0.03.
# Cycles gives 0.79 0.83 0.84 0.82 0.40 (contributionmodifier is a factor per scattering since 2026-11-10: the compounded
# c^k per level gave 0.34; the slabs are no longer 1.15 times too dense). extinctionmodifier and contributionmodifier above
# 1 are tested in M05_extinction_modifier, M05_modifier_levels and M05_modifiers_dome. With Karma's default volume limit 0
# none of the modifiers changes anything (all slabs 0.27 to 0.30, one outlier 0.38).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (160, 64)
values = []
for i in range(5):
    cx = 80 + 16 * (-4 + 2 * i)
    pix = [img.getpixel(x, y)[0] for y in range(24, 40) for x in range(cx - 10, cx + 11)]
    values.append(sum(pix) / len(pix))
base, aniso, second, secondneg, contrib = values
for name, got, want in (("base", base, 0.82), ("aniso", aniso, 0.871), ("second", second, 0.829), ("secondneg", secondneg, 0.806)):
    assert abs(got - want) <= 0.1 * want, (name, got, want, values)
assert abs(contrib - 0.446) <= 0.12 * 0.446 and contrib < 0.6 * base, ("contrib", contrib, base)
print("M05_volume_modifiers OK")
