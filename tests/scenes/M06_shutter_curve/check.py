# hython check: shutter curve (cycles:camera:shutter_curve, a preset, or cycles:camera:shutter_curve_values). Karma has no shutter curve, so
# the expectation is analytic. A bar of width 1 slides 1.5 units per frame (x = -1.5, 0, 1.5 at frames 1, 2, 3) under an orthographic camera
# (16 px per unit) with the shutter open from frame 1 to 3, so x = 3 tau - 1.5 at the fraction tau of the shutter. The curve weights the
# exposure: the alpha of a pixel on the middle row is the weighted fraction of the shutter during which the pixel centre is inside the bar.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

PRESETS = {
    "box": lambda t: 1.0,
    "triangle": lambda t: 1 - abs(2 * t - 1),
    "smooth": lambda t: 0.5 - 0.5 * math.cos(2 * math.pi * t),
    "fade_in": lambda t: t,
    "fade_out": lambda t: 1 - t,
}


def check(name, weight, img, tolerance=0.045):
    assert (img.spec().width, img.spec().height) == (192, 96)
    n = 4000
    taus = [(i + 0.5) / n for i in range(n)]
    ws = [weight(t) for t in taus]
    total = sum(ws)
    worst = 0.0
    for px in range(192):
        x = (px + 0.5 - 96) / 16
        want = sum(w for t, w in zip(taus, ws) if abs(3 * t - 1.5 - x) < 0.5) / total
        got = img.getpixel(px, 48)[3]
        worst = max(worst, abs(got - want))
        assert abs(got - want) <= tolerance, f"{name}: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
    print(f"{name}: largest deviation {worst:.3f}")


check("box (the scene)", PRESETS["box"], oiio.ImageBuf(sys.argv[1]))
for preset in ("triangle", "smooth", "fade_in", "fade_out"):
    img, _, _ = variant.render(HERE, f'string cycles:camera:shutter_curve = "{preset}"', preset, frame=2)
    check(preset, PRESETS[preset], img)
# an authored curve: 128 values of 0 and then 128 of 1 expose only the second half of the shutter
steps = ", ".join(["0"] * 128 + ["1"] * 128)
img, _, _ = variant.render(HERE, f"float[] cycles:camera:shutter_curve_values = [{steps}]", "values", frame=2)
check("authored values", lambda t: 1.0 if t >= 0.5 else 0.0, img)
print("M06_shutter_curve OK")
