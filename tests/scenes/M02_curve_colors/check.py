# hython check: displayColor of curves and points under a 0.5 ambient light, shaded by Karma's default surface. The values
# are Karma 22: region means of its render for the comparison gallery, 3x supersampled, 2026-11-10. 16 px/unit.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(x, y):
    return img.getpixel(int(96 + x * 16), int(32 - y * 16))[:3]

def near(got, want, name):
    assert all(abs(g - w) < 0.02 for g, w in zip(got, want)), f"{name}: got {got}, expected {want}"

near(at(-4.5, 1), (0.215, 0.015, 0.015), "uniform red curve")
near(at(-1.5, 1), (0.016, 0.016, 0.210), "uniform blue curve")
r, g, b = at(1.4, 1)
assert r > 2 * b and r > 0.12, f"vertex curve start should be red: {(r, g, b)}"
r, g, b = at(4.6, 1)
assert b > 2 * r and b > 0.12, f"vertex curve end should be blue: {(r, g, b)}"
near(at(-4, -1), (0.017, 0.214, 0.017), "green point")
near(at(-1, -1), (0.209, 0.018, 0.209), "magenta point")
print("M02_curve_colors OK")
