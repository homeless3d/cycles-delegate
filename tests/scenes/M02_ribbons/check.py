# hython check: curve_style (Karma's "Render Curves As"). 16 px/unit, 192x128, centre (96, 64).
# Top row: flat ribbon (style 0, faces the camera), round tubes (style 1 and unset). Middle row:
# oriented ribbons (style 2) on cubic B-splines with vertex `normals` facing the camera, tilted 60
# degrees and edge on. Bottom: a ribbon whose normal turns from the camera to edge on along its length
# (blended with the B-spline basis, so the expectation is computed here). Between: a linear curve with
# edge-on normals, which Karma (measured, Karma 21) does not orient: it stays camera-facing.
# Karma's oriented thickness agrees with these values (1.0, 0.56-0.62 for 0.5, 0, and the twisted
# series within 0.1) once its edge spread of about 0.06 is allowed for; Cycles' coverage is exact.
# Linear curves have round ends (half a disc of the width on a ribbon, a sphere on a tube) and cubic ones
# flat ends, in Karma 22 and here. The shading checks compare with a Lambert n.l, so the scene asks for Cycles' plain diffuse
# (cycles:match_karma_default_shader off), which is brighter than Karma's default surface.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def pixel(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))

def filled(x, y):
    return pixel(x, y)[3] > 0.5

def lum(x, y):
    p = pixel(x, y)
    return p[1] / p[3]

def check(name, x, y, half, edge=0.12):
    """Filled up to `half` above and below y at x, empty beyond half + edge."""
    for s in (-1, 1):
        if half > 0.1:
            assert filled(x, y + s * (half - 0.1)), f"{name}: not filled at {half - 0.1:.2f} {'above' if s > 0 else 'below'}"
        assert not filled(x, y + s * (half + edge)), f"{name}: filled at {half + edge:.2f} {'above' if s > 0 else 'below'}"


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def pixel(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))

def filled(x, y):
    return pixel(x, y)[3] > 0.5

def lum(x, y):
    p = pixel(x, y)
    return p[1] / p[3]

def thickness(x, cy):
    """Height of the ribbon at column x around y = cy, in units (sum of the alpha)."""
    column = int(math.floor(96 + x * 16))
    return sum(img.getpixel(column, row)[3] for row in range(128) if abs((64 - row - 0.5) / 16 - cy) < 0.6) / 16

def check(name, x, y, half, edge=0.12):
    """Filled up to `half` above and below y at x, empty beyond half + edge."""
    for s in (-1, 1):
        if half > 0.1:
            assert filled(x, y + s * (half - 0.1)), f"{name}: not filled at {half - 0.1:.2f} {'above' if s > 0 else 'below'}"
        assert not filled(x, y + s * (half + edge)), f"{name}: filled at {half + edge:.2f} {'above' if s > 0 else 'below'}"

check("flat ribbon", -3.5, 2.5, 0.5)
check("round curve", 0, 2.5, 0.5)
check("default curve", 3.5, 2.5, 0.5)
check("linear curve with edge-on normals stays camera-facing", -3.5, -1.25, 0.5)

for x in (-4.5, -3.5, -2.5):
    assert abs(thickness(x, 0) - 1.0) < 0.07, f"facing ribbon at {x}: {thickness(x, 0):.3f}"
for x in (-1, 0, 1):
    assert abs(thickness(x, 0) - 0.5) < 0.07, f"tilted ribbon at {x}: {thickness(x, 0):.3f}"
for x in (2.5, 3.5, 4.5):
    assert thickness(x, 0) < 0.03, f"edge-on ribbon at {x} is visible: {thickness(x, 0):.3f}"

# twisted: key normals (0, sin(22.5 k), cos(22.5 k)); the curve is a uniform cubic B-spline over x = -5..5
def twisted(x):
    u = (x + 5) / 10 * 2
    s = min(int(u), 1)
    tt = u - s
    w = [(1 - tt) ** 3 / 6, (3 * tt ** 3 - 6 * tt ** 2 + 4) / 6, (-3 * tt ** 3 + 3 * tt ** 2 + 3 * tt + 1) / 6, tt ** 3 / 6]
    ny = sum(w[k] * math.sin(math.radians(22.5 * (s + k))) for k in range(4))
    nz = sum(w[k] * math.cos(math.radians(22.5 * (s + k))) for k in range(4))
    return abs(nz) / math.hypot(ny, nz)
for x in (-4.5, -3, -1.5, 0, 1.5, 3, 4.5):
    assert abs(thickness(x, -2.5) - twisted(x)) < 0.1, f"twisted ribbon at {x}: {thickness(x, -2.5):.3f}, expected {twisted(x):.3f}"

# ends: linear curves are round (radius 0.5; the top row's curves overlap at their inner ends), cubic ones flat
for name, x, y, sign in [("flat", -5, 2.5, -1), ("default", 5, 2.5, 1), ("linear_edge", -2, -1.25, 1), ("linear_edge", -5, -1.25, -1)]:
    assert filled(x + sign * 0.42, y), f"{name}: no round end"
    assert not filled(x + sign * 0.58, y), f"{name}: end too long"
    assert filled(x + sign * 0.25, y + 0.3) and not filled(x + sign * 0.4, y + 0.42), f"{name}: end is not round"
for name, x, y, sign in [("facing", -5, 0, -1), ("tilted", -1.5, 0, -1), ("twisted", -5, -2.5, -1), ("twisted", 5, -2.5, 1)]:
    assert not filled(x + sign * 0.12, y), f"{name}: cubic end should be flat"

# shading: ribbons are flat, tubes darken towards their sides (n.z = 0.8 at 0.3 of the width)
assert abs(lum(-3.5, 2.8) / lum(-3.5, 2.5) - 1) < 0.04, "flat ribbon is not flat"
assert 0.65 < lum(0, 2.8) / lum(0, 2.5) < 0.92, "round curve should be shaded like a tube"
assert 0.65 < lum(3.5, 2.8) / lum(3.5, 2.5) < 0.92, "default curve should be a tube"
# a ribbon with its normal 60 degrees off the light receives half the light
assert abs(lum(0, 0) / lum(-3.5, 0) - 0.5) < 0.08, "tilted ribbon brightness"
print("M02_ribbons OK")
