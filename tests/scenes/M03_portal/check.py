# hython check: PortalLight (dome light seen through a 1.5 x 1.5 hole of a closed room, portal in the hole).
# Expected values are analytic, not Karma's: Karma 22 renders this scene but is far too noisy to compare
# (pixel noise 1.0 at 4096 spp against 0.05 here) and its mean lands 20 % under the analytic one.
#  - the floor under the hole sees the dome through a square of half-width 0.75 at height 2: form factor
#    (Nusselt, corner rectangles X = Y = 0.375) F = 0.1509, so the direct light is albedo * F = 0.0755 (L = 1);
#    the light bounced between the floor, ceiling and walls adds up to 25 % on top;
#  - a portal guides the sampling: the same room without portal has noise 0.128 (measured, same
#    spp); with it it must stay under 0.09. It also stops the dome light entering anywhere but through it, as Karma's do
#    (core patch 0008, M03_portal_block), which this closed room does not show.
# Karma 21 vs 22: Karma 21 gives 0.0658 under the hole (22 and the analytic value: above 0.0755); both are too noisy to compare. Cycles passes on 21 and 22.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
g = a[..., 0]
centre = g[12:20, 12:20].mean()
assert 0.0755 * 0.95 <= centre <= 0.0755 * 1.25, f"floor under the hole: {centre:.4f}, expected 0.0755 .. 0.094"
hp = g[1:-1, 1:-1] - 0.25 * (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
noise = hp.std() / g.mean()
assert noise < 0.09, f"noise {noise:.3f}: the portal does not guide the sampling (without it 0.128)"
print("M03_portal OK")
