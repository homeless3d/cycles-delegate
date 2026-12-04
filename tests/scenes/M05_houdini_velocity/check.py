# hython check: velocity blur of a volume read from a Houdini geometry file (the vector volume vel is vel.x, vel.y, vel.z). Same box and checks as M05_vdb_velocity: moving.bgeo.sc: a density-1 box of size 0.9 with a "vel" grid of (48, 0, 0) units
# per second (2 units per frame at 24 fps) that reaches 2.4 units around it. The shutter is one frame, so a lookup is
# displaced by up to +-1 unit; the box is opaque-ish (absorption 3 * density: 0.9 long, transmittance 0.067).
#   x=-6 no primvars:karma:object:vblur: the box stays sharp (as in Karma, where the velocity needs vblur)
#   x= 0 vblur = 1: the box sweeps +-1 unit, a pixel at offset u is covered a fraction of |(u-0.45, u+0.45) & [-1, 1]| / 2
#   x= 6 vblur = 1, volumevblurscale = 0.5: sweeps +-0.5 unit
# Karma 22 sweeps the box at full density (each voxel along its velocity over the shutter: M06_motionblur_volume), which the
# delegate does with Match Karma Motion Blur (the default): a pixel at offset u is as dark as the still box wherever |u| < 0.45 +
# the sweep. Cycles' own way (the setting off) advects the lookup position by the velocity found there, which is physical: the
# mean over the shutter, analytic below. Karma 21 drops volumes with vblur = 1 on this scene, so there is no Karma 21 reference.
import math
import os
import sys
import OpenImageIO as oiio

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 32)
px = lambda x, y=16: img.getpixel(x, y)[0]
inside = math.exp(-3 * 0.9)


def expected(x, centre, sweep, karma=True):
    """Mean transmittance of pixel x (8 px per unit) of a box that sweeps +-sweep around `centre`: swept at full density
    (Karma's way) or the mean over the shutter (Cycles' own)."""
    total = 0.0
    n = 16
    for k in range(n):
        u = (x + (k + 0.5) / n - centre) / 8.0
        lo, hi = max(u - 0.45, -sweep), min(u + 0.45, sweep)
        coverage = (1.0 if hi > lo else 0.0) if karma else max(hi - lo, 0.0) / (2 * sweep)
        total += 1 - coverage * (1 - inside)
    return total / n


assert abs(px(2) - 1.0) < 0.01, "backdrop"
for x in range(14, 19):  # still box: sharp
    assert abs(px(x) - inside) < 0.02, f"still box pixel {x}: {px(x):.3f}"
assert px(11) > 0.98 and px(22) > 0.98, "still box has sharp edges"
for centre, sweep, name in ((64, 1.0, "full blur"), (112, 0.5, "half blur")):
    for x in range(centre - 14, centre + 14):
        # one pixel of slack sideways: the swept grid ends on a voxel's trilinear edge
        near = [expected(x + d, centre, sweep) for d in (-1, 0, 1)]
        assert min(near) - 0.07 < px(x) < max(near) + 0.07, f"{name}, pixel {x}: {px(x):.3f}, expected {near[1]:.3f}"
own = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2, meta="metersPerUnit = 1")[0]
for centre, sweep, name in ((64, 1.0, "full blur"), (112, 0.5, "half blur")):
    for x in range(centre - 14, centre + 14):
        want = expected(x, centre, sweep, karma=False)
        got = own.getpixel(x, 16)[0]
        assert abs(got - want) < 0.07, f"{name}, Cycles' own way, pixel {x}: {got:.3f}, expected {want:.3f}"
print("M05_houdini_velocity OK")
