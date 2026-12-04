# hython check: instance motion blur over a shutter of one frame centred on frame 2 (samples at frames 1 and 3). 16 px per unit,
# 192 x 128, centre (96, 64). Analytic coverage, as M06_motionblur_xform, plus the columns Karma sweeps (measured with Karma 22 at 64
# samples: its alpha saturates to 1 over the sweep; see M9_notes_instances.md).
#  - squares (left column, x = -3): a 1 unit square moving from x = -4.5 to -1.5 during the shutter: the coverage of a point is the part of the
#    shutter during which the square is over it, zero beyond x = -5 and -1. Three ways to move it: time-sampled `positions` (y = 3),
#    `velocities` with primvars:karma:object:instance_vblur = 1 (y = 1) and a native instance with a time-sampled root (y = -2.5).
#  - nested (y = -2.5): an outer instancer with time-sampled positions placing an inner instancer of two squares (see below).
#  - the same velocities without the switch stay sharp (y = -0.5), as in Karma.
#  - bar (right, centre (3, 0.5)): 4 x 0.5, `orientations` time-sampled, -30 to +30 degrees during the shutter. A point at radius 1.5 is inside
#    the bar while the bar's angle is within asin(0.25 / 1.5) = 9.6 degrees of the point's angle: 19.2 / 60 = 0.32 of the shutter inside
#    the sweep (and on the opposite side), 0 outside it. The centre is always covered.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def alpha(px, py, radius=0):
    values = [img.getpixel(px + i, py + j)[3] for i in range(-radius, radius + 1) for j in range(-radius, radius + 1)]
    return sum(values) / len(values)


def coverage(x, steps=2000):
    """Fraction of the shutter during which the square (centre -4.5 to -1.5) covers x."""
    return sum(1 for i in range(steps) if abs(x - (-4.5 + 3.0 * (i + 0.5) / steps)) < 0.5) / steps


def check_slide(name, y):
    row = int(round(64 - y * 16))
    worst = 0.0
    for px in range(0, 100):
        x = (px + 0.5 - 96) / 16
        got = sum(img.getpixel(px, row + dy)[3] for dy in (-4, 0, 4)) / 3  # the square is 16 px tall
        want = coverage(x)
        worst = max(worst, abs(got - want))
        assert abs(got - want) <= 0.07, f"{name}: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
    xs = [px for px in range(100) if img.getpixel(px, row)[3] > 0.02]
    print(f"{name}: swept columns {xs[0]}..{xs[-1]}, worst error {worst:.3f}")
    return xs[0], xs[-1]


extents = {name: check_slide(name, y) for name, y in (("positions", 3), ("velocities", 1), ("native", -2.5))}
# the sweep is x = -5 to -1: Karma 22 (21 the same) sweeps columns 17..78 (positions), 17..79 (velocities)
# and 16..79 (native), its alpha saturated to 1 over them
for name, (a, b) in extents.items():
    ka, kb = {"positions": (17, 78), "velocities": (17, 79), "native": (16, 79)}[name]
    assert abs(a - ka) <= 2 and abs(b - kb) <= 2, f"{name}: swept columns {a}..{b}, Karma sweeps {ka}..{kb}"

# nested (y = -2.5): the outer instancer moves 1.5 units per frame (centre 2.25 to 3.75 during the shutter), the inner one has two squares
# at -0.75 and +0.75 from it
def pair_coverage(x, steps=2000):
    n = 0
    for i in range(steps):
        c = 2.25 + 1.5 * (i + 0.5) / steps
        n += abs(x - (c - 0.75)) < 0.5 or abs(x - (c + 0.75)) < 0.5
    return n / steps


row = int(round(64 + 2.5 * 16))
worst = 0.0
for px in range(100, 192):
    x = (px + 0.5 - 96) / 16
    got = sum(img.getpixel(px, row + dy)[3] for dy in (-4, 0, 4)) / 3
    worst = max(worst, abs(got - pair_coverage(x)))
    assert abs(got - pair_coverage(x)) <= 0.07, f"nested: coverage at x={x:.2f} is {got:.3f}, expected {pair_coverage(x):.3f}"
xs = [px for px in range(100, 192) if img.getpixel(px, row)[3] > 0.02]
assert abs(xs[0] - 112) <= 2 and abs(xs[-1] - 175) <= 2, f"nested: swept columns {xs[0]}..{xs[-1]}, Karma sweeps 112..175"
print(f"nested: worst error {worst:.3f}")

# without instance_vblur the velocities do nothing
row = int(round(64 + 0.5 * 16))
assert alpha(48, row) > 0.98 and alpha(48 + 7, row) > 0.98 and alpha(48 - 7, row) > 0.98
assert alpha(48 + 12, row) < 0.01 and alpha(48 - 12, row) < 0.01, "the instancer without instance_vblur is blurred"


def spinner(angle, radius=1.5):
    t = math.radians(angle)
    return alpha(round(96 + 48 + 16 * radius * math.cos(t)), round(64 - 8 - 16 * radius * math.sin(t)), 1)


assert alpha(144, 56) > 0.95, "the bar's centre must stay covered"
for angle in (0, 15, -15, 180, 195):
    assert abs(spinner(angle) - 0.32) <= 0.09, f"bar alpha at {angle} deg is {spinner(angle):.3f}, expected ~0.32"
for angle in (50, -50, 90, 130, -90):
    assert spinner(angle) <= 0.03, f"bar leaks at {angle} deg: {spinner(angle):.3f}"
print("M09_instance_motion OK")
