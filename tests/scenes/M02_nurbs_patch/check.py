# hython check: NurbsPatch tessellation. 16 px/unit, 192x96, centre (96, 48).
# Coverage comes from the patch extents (Karma renders the same silhouettes, one pixel wider at the
# right/top edges). Brightness under the distant light is albedo * n.z, so the ratio to the flat
# patch (n.z = 1) is an analytic check of weights, knots and normals. Karma shades its patches as
# plain meshes (the mesh of the control points), so shading is not compared with it; the generated st
# is Karma's, one tile per face of that mesh (M02_nurbs_st).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def px(x, y):
    # the pixel containing (x, y); its centre is half a pixel from the pixel corner
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(48 - y * 16)))

def centre(x, y):
    # world coordinates of the centre of the pixel containing (x, y)
    return (math.floor(96 + x * 16) + 0.5 - 96) / 16, (48 - math.floor(48 - y * 16) - 0.5) / 16

def filled(x, y):
    return px(x, y)[3] > 0.5

# silhouettes: flat x -5.5..-3.5 y +-1.5, bump x -2.5..0.5 y +-2, cylinder x 2.5..5.5 y +-2
for x, y, want in [(-5.3, 1.3, True), (-3.7, -1.3, True), (-5.8, 0, False), (-3.2, 0, False), (-4.5, 1.8, False),
                   (-2.3, 1.8, True), (0.3, -1.8, True), (-2.8, 0, False), (0.8, 0, False), (-1, 2.3, False),
                   (2.7, 1.8, True), (5.3, -1.8, True), (2.2, 0, False), (5.8, 0, False), (4, 2.3, False)]:
    assert filled(x, y) == want, f"({x}, {y}) filled={not want}, expected {want}"

# st of the flat patch: its control mesh has two faces, so the quadrants appear twice, one above the other, each with
# red/green on top and blue/yellow below (as in Karma 21 and 22)
def dominant(p):
    r, g, b = p[:3]
    hi = max(r, g, b)
    if hi < 0.02:
        return "black"
    return "yellow" if r > 0.5 * hi and g > 0.5 * hi else "red" if r == hi else "green" if g == hi else "blue"
for x, y, want in [(-5, 1.2, "red"), (-4, 1.2, "green"), (-5, 0.3, "blue"), (-4, 0.3, "yellow"),
                   (-5, -0.3, "red"), (-4, -0.3, "green"), (-5, -1.2, "blue"), (-4, -1.2, "yellow")]:
    got = dominant(px(x, y))
    assert got == want, f"flat uv at ({x}, {y}): {got}, expected {want}"

def lum(x, y):
    p = px(x, y)
    return p[1] / p[3]

# half cylinder: rational quadratic arc of radius 1.5 around x = 4, so n.z = sqrt(1 - (dx / 1.5)^2);
# its crest (n.z = 1) is the reference for the brightness
c0 = lum(4, 0)
assert c0 > 0.05, f"too dark: {c0}"
for dx in (-0.9, -0.6, 0.0, 0.6, 0.9):
    cx, _ = centre(4 + dx, 0)
    expected = math.sqrt(1 - ((cx - 4) / 1.5) ** 2)
    got = lum(4 + dx, 0) / c0
    assert abs(got - expected) < 0.035, f"cylinder dx={dx}: ratio {got:.3f}, expected {expected:.3f}"

# bicubic Bezier bump (control z = 3 on the four inner points): n.z from an independent evaluation
def bernstein(t):
    s = 1 - t
    return [s ** 3, 3 * s * s * t, 3 * s * t * t, t ** 3]
def dbernstein(t):
    s = 1 - t
    return [-3 * s * s, 3 * s * s - 6 * s * t, 6 * s * t - 3 * t * t, 3 * t * t]
xs = [-2.5, -1.5, -0.5, 0.5]
ys = [-2, -0.7, 0.7, 2]
z = [[0, 0, 0, 0], [0, 3, 3, 0], [0, 3, 3, 0], [0, 0, 0, 0]]  # z[j][i]
def surface(u, v):
    bu, bv = bernstein(u), bernstein(v)
    return (sum(bu[i] * xs[i] for i in range(4)), sum(bv[j] * ys[j] for j in range(4)),
            sum(bu[i] * bv[j] * z[j][i] for i in range(4) for j in range(4)))
def normal_z(x, y):
    u = (x + 2.5) / 3.0
    lo, hi = 0.0, 1.0
    for _ in range(60):  # y(v) is monotonic
        mid = (lo + hi) / 2
        if surface(0, mid)[1] < y:
            lo = mid
        else:
            hi = mid
    v = (lo + hi) / 2
    bu, bv, du, dv = bernstein(u), bernstein(v), dbernstein(u), dbernstein(v)
    su = [sum(du[i] * bv[j] * c for i in range(4) for j in range(4) for c in [(xs[i], ys[j], z[j][i])[k]]) for k in range(3)]
    sv = [sum(bu[i] * dv[j] * c for i in range(4) for j in range(4) for c in [(xs[i], ys[j], z[j][i])[k]]) for k in range(3)]
    n = [su[1] * sv[2] - su[2] * sv[1], su[2] * sv[0] - su[0] * sv[2], su[0] * sv[1] - su[1] * sv[0]]
    return abs(n[2]) / math.sqrt(sum(c * c for c in n))
for x, y in [(-2.0, 0.0), (-1.75, 0.9), (-1.0, 1.4), (-1.0, 0.0), (-0.3, 0.0), (-1.0, -1.5), (-0.1, 1.0)]:
    expected = normal_z(*centre(x, y))
    got = lum(x, y) / c0
    assert abs(got - expected) < 0.07, f"bump at ({x}, {y}): {got:.3f}, expected {expected:.3f}"
print("M02_nurbs_patch OK")
