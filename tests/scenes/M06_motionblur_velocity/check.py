# hython check: velocity and acceleration blur. Quads without point samples carry a `velocities`
# (and `accelerations`) primvar in units per second; with 24 fps and a shutter of one frame centred
# on frame 2 (+-1/48 s):
#  - "moving" (top, y=2): v = 72 u/s = 3 u/frame, so it sweeps x = -1.5 .. 1.5, i.e. coverage 1/3
#    over x in [-1, 1] that ramps to 0 at x = +-2.
#  - "accelerating" (bottom, y=-2): v = 0, a = 6912 u/s^2, so the offset is 1.5 * u^2 for u = |2t|
#    uniform in [0, 1] (CDF sqrt(s / 1.5)); coverage at x is F(x + .5) - F(x - .5).
#  - "still" (middle) has velocities but no `primvars:karma:object:vblur`: Karma (21 and 22) leaves it
#    sharp, and so does the delegate.
# Karma 22 sweeps the same extents ("moving" x = -2..2, "accelerating" x = -0.5..2) but its alpha
# saturates to 1 over them, so only the extents (zero outside them) are shared with its image.
# 192x96 px, 16 px per unit, x = 0 at px 96.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def cdf(s):
    return 0.0 if s <= 0 else 1.0 if s >= 1.5 else (s / 1.5) ** 0.5

def moving(x):
    return max(0.0, min(1 / 3, (2 - abs(x)) / 3))

def accelerating(x):
    return cdf(x + 0.5) - cdf(x - 0.5)

def sample(px, row):
    return img.getpixel(px, row)[3]

for x in (-2.5, -1.7, -1.5, -1.0, 0.0, 1.0, 1.5, 1.7, 2.5):
    px = int(96 + 16 * x)
    got, want = sample(px, 16), moving(x + 1 / 32)
    assert abs(got - want) <= 0.06, f"velocity blur at x={x}: {got:.3f}, expected {want:.3f}"
for x in (-1.0, -0.25, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5):
    px = int(96 + 16 * x)
    got, want = sample(px, 80), accelerating(x + 1 / 32)
    assert abs(got - want) <= 0.08, f"acceleration blur at x={x}: {got:.3f}, expected {want:.3f}"
for px, want in ((96, 1.0), (90, 1.0), (70, 0.0), (122, 0.0)):
    got = sample(px, 48)
    assert abs(got - want) <= 0.03, f"a quad without vblur is blurred at px {px}: {got:.3f}"
print("M06_motionblur_velocity OK")
