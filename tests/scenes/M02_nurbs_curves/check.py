# hython check: NurbsCurves. 16 px/unit, 192x96, centre (96, 48). The curves are evaluated here with
# an independent Cox-de Boor recursion and the image must be covered on them and empty away from
# them. Karma draws the control polygon of a NurbsCurves prim (it ignores the order, the knots and
# the weights, measured: its image is that of a linear BasisCurves through the same points), so only the linear
# curve is compared with it, including the round ends and joints; the expectations are analytic.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def filled(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(48 - y * 16)))[3] > 0.5

def basis(i, p, u, k):
    if p == 0:
        return 1.0 if k[i] <= u < k[i + 1] else 0.0
    a = b = 0.0
    if k[i + p] != k[i]:
        a = (u - k[i]) / (k[i + p] - k[i]) * basis(i, p - 1, u, k)
    if k[i + p + 1] != k[i + 1]:
        b = (k[i + p + 1] - u) / (k[i + p + 1] - k[i + 1]) * basis(i + 1, p - 1, u, k)
    return a + b

def curve(points, weights, order, knots, u):
    u = min(u, knots[-1] - 1e-9)
    w = [basis(i, order - 1, u, knots) * weights[i] for i in range(len(points))]
    s = sum(w)
    return tuple(sum(w[i] * points[i][d] for i in range(len(points))) / s for d in range(2))

pts = [(-5.5, -1.5), (-5.5, 1.5), (-4, 1.5), (-2.5, 1.5), (-2.5, -1.5),
       (-1.5, -1.5), (-1.5, 0), (0, 0), (1.5, 0), (1.5, -1.5),
       (2.5, -1.5), (4, 1.5), (5.5, -1.5)]
r = math.sqrt(0.5)
wts = [1, 1, 1, 1, 1, 1, r, 1, r, 1, 1, 1, 1]
widths = [0.3] * 10 + [0.1, 0.1, 0.7]

# cubic B-spline: on the curve filled, 0.4 off it empty
k1 = [0, 0, 0, 0, 0.5, 1, 1, 1, 1]
for t in [0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95]:
    x, y = curve(pts[0:5], [1] * 5, 4, k1, t)
    assert filled(x, y), f"cubic at t={t}: ({x:.2f}, {y:.2f}) not drawn"
    x2, y2 = curve(pts[0:5], [1] * 5, 4, k1, t + 1e-3)
    nx, ny = -(y2 - y), x2 - x
    n = math.hypot(nx, ny)
    for side in (-1, 1):
        assert not filled(x + side * 0.4 * nx / n, y + side * 0.4 * ny / n), f"cubic t={t}: drawn 0.4 beside the curve"

# the control polygon corner (-5.5, 1.5) is far from the B-spline, which cuts the corner
assert not filled(-5.45, 1.45), "cubic follows the control polygon"

# rational half circle: radius 1.5 around (0, -1.5)
for t in [0.05, 0.25, 0.5, 0.75, 0.95]:
    x, y = curve(pts[5:10], wts[5:10], 3, [0, 0, 0, 0.5, 0.5, 1, 1, 1], t)
    assert abs(math.hypot(x, y + 1.5) - 1.5) < 1e-6, "test evaluator is wrong"
    assert filled(x, y), f"circle at t={t} not drawn"
    for rr in (1.0, 2.0):
        assert not filled(x * rr / 1.5, (y + 1.5) * rr / 1.5 - 1.5), f"circle t={t}: drawn at radius {rr}"

# Round ends of radius width / 2, as Karma's: on the cubic (end (-5.5, -1.5), width 0.3) and the half circle
assert filled(-5.5, -1.6) and not filled(-5.5, -1.75), "cubic: no round end"
assert filled(1.5, -1.6) and not filled(1.5, -1.75), "half circle: no round end"

# linear curve: first segment width 0.1, second grows from 0.1 to 0.7
assert filled(3.25, 0.0) and not filled(3.25 + 0.4, 0.0 - 0.2), "linear first segment"
x, y = 4 + 1.5 * 0.8, 1.5 - 3.0 * 0.8  # t = 0.8 along the second segment: width 0.1 + 0.6 * 0.8
assert filled(x, y)
nx, ny = 3.0 / math.hypot(1.5, 3.0), 1.5 / math.hypot(1.5, 3.0)
assert filled(x + 0.25 * nx, y + 0.25 * ny) and filled(x - 0.25 * nx, y - 0.25 * ny), "linear taper too thin"
assert not filled(x + 0.5 * nx, y + 0.5 * ny), "linear taper too thick"
# its end is a sphere of radius 0.35 on (5.5, -1.5): 0.3 past the end, and nothing at 0.45
assert filled(5.5 + 0.3 * nx, -1.5 + 0.3 * ny) and not filled(5.5 + 0.45 * nx, -1.5 + 0.45 * ny), "linear: round end"
ux, uy = 1.5 / math.hypot(1.5, 3.0), -3.0 / math.hypot(1.5, 3.0)
assert filled(5.5 + 0.28 * ux, -1.5 + 0.28 * uy) and not filled(5.5 + 0.42 * ux, -1.5 + 0.42 * uy), "linear: round end along the curve"
print("M02_nurbs_curves OK")
