# hython check: generic primvars on NURBS patches and curves, ribbons and discs, read by a material
# under a dome of 1 (pixel = value, as in M02_primvars). 16 px/unit, 192x128, centre (96, 64).
# Karma shades this scene differently (its UsdPreviewSurface does not give pixel = value) and does
# not evaluate NURBS primvars the same way, so the values are analytic.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def rgb(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))[:3]

def near(got, want, name, tol=0.05):
    assert all(abs(g - w) < tol for g, w in zip(got, want)), f"{name}: got {tuple(round(g, 3) for g in got)}, expected {want}"

def gray(x, y, want, name, tol=0.05):
    near(rgb(x, y), (want,) * 3, name, tol)

# NURBS patch, vertex t on the control points: t = (x + 5.5) / 3
for x in (-5.2, -4.5, -4.0, -3.2, -2.8):
    gray(x, 3, (x + 5.5) / 3, f"patch at x={x}")
# own st (reversed in U) under the quadrants texture: red/green on top, blue/yellow below, swapped sides
def dominant(p):
    r, g, b = p
    hi = max(r, g, b)
    return "yellow" if r > 0.5 * hi and g > 0.5 * hi else "red" if r == hi else "green" if g == hi else "blue"
for x, y, want in [(-0.8, 3.5, "green"), (0.8, 3.5, "red"), (-0.8, 2.5, "yellow"), (0.8, 2.5, "blue")]:
    got = dominant(rgb(x, y))
    assert got == want, f"own st at ({x}, {y}): {got}, expected {want}"
# NurbsCurves curve, vertex t: t = (x - 3) / 2.5
for x in (3.3, 4.0, 4.6, 5.2):
    gray(x, 3, (x - 3) / 2.5, f"curve at x={x}")
# flat ribbon: t = (x + 5) / 4
for x in (-4.6, -3.5, -2.0, -1.4):
    gray(x, -1, (x + 5) / 4, f"ribbon at x={x}")
# discs: one value per point, constant over the disc
for cx, want in [(1, 0.2), (3, 0.5), (5, 0.8)]:
    for dx in (-0.4, 0.0, 0.4):
        gray(cx + dx, -1, want, f"disc at x={cx} offset {dx}")
print("M02_primvars_geometry OK")
