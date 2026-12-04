# Shared by the deformation motion blur checks (run with hython). A quad's left edge is fixed and
# its right edge follows the authored `points` time samples (piecewise linear in time); the shutter
# spans [open, close] frames around the frame husk renders. The coverage of a pixel column is the
# fraction of the shutter during which the right edge is beyond it, so the whole alpha profile
# along the middle row follows from the stage. Cycles must match it within noise at every pixel
# (Karma's alpha saturates to 1 over the swept range, so it has no profile to compare with).
import sys
import OpenImageIO as oiio
from pxr import Usd, UsdGeom


def expected_profile(scene, prim="/World/stretcher"):
    stage = Usd.Stage.Open(scene)
    frame = stage.GetStartTimeCode()
    cam = UsdGeom.Camera(stage.GetPrimAtPath("/World/cam"))
    op = cam.GetPrim().GetAttribute("shutter:open").Get()
    cl = cam.GetPrim().GetAttribute("shutter:close").Get()
    points = UsdGeom.Mesh(stage.GetPrimAtPath(prim)).GetPointsAttr()
    times = points.GetTimeSamples()
    edge = [points.Get(t)[1][0] for t in times]  # x of the right edge

    def x_at(t):
        if t <= times[0]:
            return edge[0]
        for i in range(1, len(times)):
            if t <= times[i]:
                return edge[i - 1] + (edge[i] - edge[i - 1]) * (t - times[i - 1]) / (times[i] - times[i - 1])
        return edge[-1]

    steps = 4000
    ends = [x_at(frame + op + (cl - op) * (i + 0.5) / steps) for i in range(steps)]
    return lambda x: sum(1 for e in ends if e > x) / steps


def check_extent(name, img, row, karma, tolerance=2):
    """The columns where alpha > 0.02 on `row` span what Karma 22 sweeps (`karma` = its first and last column,
    measured with 256 path-traced samples; Karma 21 gives the same). Its alpha saturates to 1 there."""
    xs = [x for x in range(img.spec().width) if img.getpixel(x, row)[3] > 0.02]
    assert xs and abs(xs[0] - karma[0]) <= tolerance and abs(xs[-1] - karma[1]) <= tolerance, \
        f"{name}: swept columns {xs[0]}..{xs[-1]} on row {row}, Karma 22 sweeps {karma[0]}..{karma[1]}"


def check(name, scene, exr, tolerance=0.035, karma_extent=None):
    img = oiio.ImageBuf(exr)
    assert (img.spec().width, img.spec().height) == (192, 96)
    coverage = expected_profile(scene)
    worst = 0.0
    for px in range(76, 190):  # right of the fixed left edge (x = -2)
        x = (px + 0.5 - 96) / 16  # 16 px per unit, x = 0 at px 96
        got = img.getpixel(px, 48)[3]
        want = coverage(x)
        worst = max(worst, abs(got - want))
        assert abs(got - want) <= tolerance, f"{name}: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
    # the whole quad height is blurred the same way
    for py in (36, 60):
        for px in (100, 120, 140):
            a, b = img.getpixel(px, py)[3], img.getpixel(px, 48)[3]
            assert abs(a - b) <= 0.06, f"{name}: coverage differs between rows at px {px}"
    if karma_extent:
        check_extent(name, img, 48, karma_extent)
    print(f"{name} OK (largest deviation {worst:.3f})")


def check_rows(name, img, y0, expected, ppu=16, step=1.1, tolerance=2):
    """Per-object motion blur scenes stack one object per row: row `i` is at y = y0 - step * i units (orthographic, `ppu` pixels per
    unit, y = 0 in the middle of the image). `expected` maps a label to the first and last column where alpha > 0.02, as Karma 22 sweeps them
    (alpha saturated to 1 there); a label starting with `~` marks a row Karma cannot be compared on (its name is Cycles-specific, or Karma does
    something else, said in the check), measured on the Cycles semantics instead."""
    height = img.spec().height
    for i, (label, (first, last)) in enumerate(expected.items()):
        row = int(round(height / 2 - ppu * (y0 - step * i)))
        xs = [x for x in range(img.spec().width) if img.getpixel(x, row)[3] > 0.02]
        assert xs, f"{name}: {label} (row {row}) left no pixel"
        assert abs(xs[0] - first) <= tolerance and abs(xs[-1] - last) <= tolerance, \
            f"{name}: {label} sweeps columns {xs[0]}..{xs[-1]}, expected {first}..{last}"


def shutter_coverage(path, half, open=1.5, close=2.5, samples=4000):
    """Fraction of the shutter during which a body of half-width `half` centred at path(t) covers x (path: frame -> centre x)."""
    centres = [path(open + (close - open) * (i + 0.5) / samples) for i in range(samples)]
    return lambda x: sum(1 for c in centres if abs(c - x) < half) / samples
