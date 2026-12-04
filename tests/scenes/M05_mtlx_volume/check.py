# hython check: MaterialX volume graphs on the density-1 box (1.9 long, density integral 1.9) in front of an
# emissive backdrop of 1.0, 8 px per unit, boxes at x = -6, -2, 2, 6 (pixels 16, 48, 80, 112):
#   absorb  ND_volume(vdf = ND_absorption_vdf(0.5 * density))               exp(-0.95) = 0.387 (Karma 21: 0.411)
#   mix     ND_mix_vdf(absorption 1.0 * density, nothing, mix 0.5)           0.387          (Karma 21: 0.411)
#   emit    ND_volume(edf = ND_uniform_edf((1, 0.5, 0) * density))           backdrop + 1.9 * colour = (2.9, 1.95, 1.0)
#                                                                            (Karma 21: 2.67, 1.83, 1.0)
#   scaled  ND_multiply_volumeshaderF(ND_volume(absorption 1.0 * density), 0.5)  0.387 (Karma 21: 0.25, quantised to
#                                                                            1/4 samples; the coefficient is halved)
# Analytic values, with Karma 21 as a sanity check (Karma 22.0.466 on 2026-11-08: absorb 0.441, mix 0.382, emit (3.0, 2.0, 1.0), scaled 0.0 (opaque); noisy, so still no reference).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 32)
px = lambda x, y=16: img.getpixel(x, y)[:3]

assert max(abs(c - 1.0) for c in px(2)) < 0.01 and max(abs(c - 1.0) for c in px(126, 30)) < 0.01, "backdrop"
want = math.exp(-0.95)
for x, name in ((16, "ND_absorption_vdf"), (48, "ND_mix_vdf"), (112, "ND_multiply_volumeshaderF")):
    got = px(x)
    assert all(abs(c - want) < 0.04 * want for c in got), f"{name}: {got}, expected {want:.4f}"
got = px(80)
for c, w in zip(got, (2.9, 1.95, 1.0)):
    assert abs(c - w) < 0.05 * w, f"ND_uniform_edf: {got}, expected (2.9, 1.95, 1.0)"
print("M05_mtlx_volume OK")
