# hython check: rolling shutter (cycles:camera:rolling_shutter = top, rolling_shutter_duration). Karma has none, so the expectation is analytic.
# A bar of width 1 slides 1.5 units per frame (x = -1.5, 0, 1.5 at frames 1, 2, 3, under an orthographic camera, 16 px per unit) and the shutter
# is open from frame 1 to 3: x = 3 tau - 1.5 at the fraction tau of the shutter. With a rolling shutter row r of the image (0 at the top) is
# exposed at tau = (r + 0.5) / 96 when the duration is 0, so the bar is sharp and sheared from -1.5 at the top to +1.5 at the bottom. A longer
# duration d blends towards the plain motion blur (1 is no rolling shutter at all): the exposure of a row is spread over a fraction d of the
# shutter centred on its time (Cycles' formula: t = (tau_blur - 0.5) d + (tau_row - 0.5)(1 - d) + 0.5, tau_blur uniform over the shutter).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

H = 96


def check(name, img, duration, tolerance=0.06):
    assert (img.spec().width, img.spec().height) == (192, H)
    n = 400
    worst = 0.0
    for row in range(20, 77, 8):  # the bar is 4 units (64 px) tall around the centre
        tau_row = (row + 0.5) / H
        times = [(((i + 0.5) / n) - 0.5) * duration + (tau_row - 0.5) * (1 - duration) + 0.5 for i in range(n)]
        for px in range(192):
            x = (px + 0.5 - 96) / 16
            # sharp edges (duration 0) are antialiased: accept anything between the coverage a pixel to the left and to the right
            cover = lambda xx: sum(1 for t in times if abs(3 * t - 1.5 - xx) < 0.5) / n
            lo, hi = min(cover(x - 0.0625), cover(x), cover(x + 0.0625)), max(cover(x - 0.0625), cover(x), cover(x + 0.0625))
            got = img.getpixel(px, row)[3]
            worst = max(worst, lo - got, got - hi)
            assert lo - tolerance <= got <= hi + tolerance, f"{name}: row {row} at x={x:.2f} is {got:.3f}, expected {lo:.3f}..{hi:.3f}"
    print(f"{name}: largest deviation {worst:.3f}")


for duration in (0.0, 0.5):
    img, _, _ = variant.render(
        HERE, f'string cycles:camera:rolling_shutter = "top"\ndouble cycles:camera:rolling_shutter_duration = {duration}',
        f"top_{duration}", frame=2)
    check(f"rolling shutter, duration {duration}", img, duration)
# the scene itself has no rolling shutter: the bar is blurred alike on every row (the centre column is covered for a third of the shutter)
img = oiio.ImageBuf(sys.argv[1])
for row in (24, 72):
    assert abs(img.getpixel(96, row)[3] - 1 / 3) < 0.05, f'row {row}: {img.getpixel(96, row)[3]:.3f}'
print("M06_rolling_shutter OK")
