# hython check: ends and joints of curves. 16 px/unit, 192x128, centre (96, 64). The coverage is compared with the distance
# to each linear curve: inside by radius - 0.1 and outside by radius + 0.1 (the swept sphere or disc Karma 21 and 22
# draw; their images pass this part of the check, and cubic curves end flat in them too).
# NURBS curves keep their exact shape (Karma draws their control polygon, see M02_nurbs_curves) with Karma's round ends.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

def filled(x, y):
    return img.getpixel(int(math.floor(96 + x * 16)), int(math.floor(64 - y * 16)))[3] > 0.5

def centre(x, y):
    return (math.floor(96 + x * 16) + 0.5 - 96) / 16, (64 - math.floor(64 - y * 16) - 0.5) / 16

def margin(px, py, points, widths):
    """Distance outside the swept disc of a polyline (negative inside); the radius is interpolated along each segment."""
    best = 1e9
    for (ax, ay), (bx, by), wa, wb in zip(points, points[1:], widths, widths[1:]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy) - (wa + (wb - wa) * t) / 2)
    return best

polylines = {
    "tube": ([(-5.2, 3), (-2.8, 3)], [0.8, 0.8]),
    "ribbon": ([(-1.2, 3), (1.2, 3)], [0.8, 0.8]),
    "bent tube": ([(-5.2, 0.2), (-4, 1.6), (-2.8, 0.2)], [0.5] * 3),
    "bent ribbon": ([(-1.2, 0.2), (0, 1.6), (1.2, 0.2)], [0.5] * 3),
    "taper tube": ([(-5.2, -1), (-2.8, -1)], [0.1, 0.8]),
    "taper ribbon": ([(-1.2, -1), (1.2, -1)], [0.1, 0.8]),
    "rectangle": ([(-5.2, -3.4), (-5.2, -2.2), (-4, -2.2), (-2.8, -2.2), (-2.8, -3.4)], [0.3] * 5),
}
# every pixel of the box around each polyline, for the two curves that taper the swept shape is close to the interpolation
for name, (points, widths) in polylines.items():
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    r = max(widths) / 2 + 0.3
    row = int(math.floor(64 - (max(ys) + r) * 16))
    while row <= int(math.floor(64 - (min(ys) - r) * 16)):
        col = int(math.floor(96 + (min(xs) - r) * 16))
        while col <= int(math.floor(96 + (max(xs) + r) * 16)):
            x, y = (col + 0.5 - 96) / 16, (64 - row - 0.5) / 16
            m = margin(x, y, points, widths)
            if m < -0.1:
                assert filled(x, y), f"{name}: ({x:.2f}, {y:.2f}) is {-m:.2f} inside and not drawn"
            if m > 0.1:
                assert not filled(x, y), f"{name}: ({x:.2f}, {y:.2f}) is {m:.2f} outside and drawn"
            col += 1
        row += 1

# cubic curves end flat at their end points (x 2.8..5.2)
for name, y in (("cubic tube", 3), ("cubic ribbon", 0.9)):
    assert filled(2.9, y) and filled(5.1, y), f"{name}: too short"
    assert not filled(2.7, y) and not filled(5.3, y), f"{name}: ends should be flat"

# NURBS curves: smooth (the corner of the control polygon stays empty) with round ends (radius 0.15) at y = -3.4
for name, x0 in (("nurbs tube", -1.2), ("nurbs ribbon", 2.8)):
    assert not filled(x0 + 0.05, -2.25), f"{name}: follows the control polygon"
    assert filled(x0, -3.5) and not filled(x0, -3.65), f"{name}: no round end"
    assert filled(x0 + 2.4, -3.5) and not filled(x0 + 2.4, -3.65), f"{name}: no round end"
print("M02_curve_caps OK")
