# hython check: `v` on native instances (scene.usda). Measured with Karma 22 (22.0.466, 64 samples): a native instance's own
# primvars:karma:object:instance_vblur and a vblur on the prototype's mesh do nothing (Karma refuses vblur per instance with an error
# and blurs none of the rows); the Render Settings' karma:object:instance_vblur = 1 (the fallback of every object) blurs all four by `v`.
#  - base render: the four squares are sharp, 16 px wide.
#  - variant with the settings' fallback: each square sweeps 3 units over the shutter, x = -4.5 to -1.5 (the last row 4.5 to 1.5
#    the other way); the coverage of a column is the share of the shutter the square is over it (analytic, as M09_instance_motion).
#    Karma's alpha saturates to 1 over the sweep, so only its swept columns are compared: 21..75, 18..75, 20..74 and 116..172 (its
#    faint ends, coverage below 0.1, come and go with the noise).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

ROWS = {3: (-3, (21, 75)), 1: (-3, (18, 75)), -1: (-3, (20, 74)), -3: (3, (116, 172))}  # y: (x of the square, Karma's columns)


def columns(img, y):
    row = int(round(64 - y * 16))
    return [px for px in range(192) if img.getpixel(px, row)[3] > 0.02]


def coverage(x, start, steps=2000):
    """Share of the shutter during which a unit square whose centre moves from `start` by 3 units covers x."""
    sign = 1 if start < 0 else -1
    return sum(1 for i in range(steps) if abs(x - (start + sign * 3.0 * (i + 0.5) / steps)) < 0.5) / steps


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)
for y, (x0, _) in ROWS.items():
    xs = columns(img, y)
    centre = 96 + 16 * x0
    assert xs and xs[0] >= centre - 9 and xs[-1] <= centre + 8 and len(xs) <= 17, f"y={y}: sharp square expected, columns {xs[:1]}..{xs[-1:]}"

blur, _, _ = variant.render(HERE, "int karma:object:instance_vblur = 1", "settings_instance_vblur", frame=2)
for y, (_, (ka, kb)) in ROWS.items():
    row = int(round(64 - y * 16))
    start = -4.5 if y != -3 else 4.5
    worst = 0.0
    for px in (range(0, 100) if y != -3 else range(96, 192)):
        x = (px + 0.5 - 96) / 16
        got = sum(blur.getpixel(px, row + dy)[3] for dy in (-4, 0, 4)) / 3
        want = coverage(x, start)
        worst = max(worst, abs(got - want))
        assert abs(got - want) <= 0.07, f"y={y}: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
    xs = columns(blur, y)
    assert abs(xs[0] - ka) <= 5 and abs(xs[-1] - kb) <= 5, f"y={y}: swept columns {xs[0]}..{xs[-1]}, Karma sweeps {ka}..{kb}"
    print(f"y={y}: swept {xs[0]}..{xs[-1]} (Karma {ka}..{kb}), worst coverage error {worst:.3f}")
print("M09_native_instance_velocity OK")
