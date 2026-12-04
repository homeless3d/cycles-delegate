# hython check: deformation blur of points (spheres of width 1). The upper point follows `points` samples (x = -1, 0, 3 at frames 1, 2, 3, the
# shutter from frame 1.5 to 2.5: -0.5 -> 0 -> 1.5, piecewise linear), the lower one moves at 24 units per second (one per frame) with Velocity
# Blur on (-0.5 -> 0.5). Orthographic, 16 px per unit, the sphere centres on rows 24 and 72: the alpha along those rows is the fraction of the
# shutter during which the pixel centre is inside the sphere (radius 0.5, 0.499 on the row). Karma 22 sweeps columns 80..127 and 79..111.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

TIMES, XS, R = (1, 2, 3), (-1.0, 0.0, 3.0), 0.499
OPEN, CLOSE = 1.5, 2.5


def sampled(t):
    for i in range(1, len(TIMES)):
        if t <= TIMES[i]:
            return XS[i - 1] + (XS[i] - XS[i - 1]) * (t - TIMES[i - 1]) / (TIMES[i] - TIMES[i - 1])
    return XS[-1]


def coverage(path, x):
    n = 4000
    return sum(1 for i in range(n) if abs(path(OPEN + (CLOSE - OPEN) * (i + 0.5) / n) - x) < R) / n


def check(label, img):
    assert (img.spec().width, img.spec().height) == (192, 96)
    for name, row, path, karma in (("points samples", 24, sampled, (80, 127)), ("velocities", 72, lambda t: t - 2.0, (79, 111))):
        worst = 0.0
        for px in range(192):
            x = (px + 0.5 - 96) / 16
            got, want = img.getpixel(px, row)[3], coverage(path, x)
            worst = max(worst, abs(got - want))
            assert abs(got - want) <= 0.05, f"{label}, {name}: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
        cols = [px for px in range(192) if img.getpixel(px, row)[3] > 0.02]
        assert abs(cols[0] - karma[0]) <= 2 and abs(cols[-1] - karma[1]) <= 2, f"{label}, {name}: swept columns {cols[0]}..{cols[-1]}, Karma 22 {karma}"
        print(f"{label}, {name}: swept columns {cols[0]}..{cols[-1]}, largest deviation {worst:.3f}")


check("spheres", oiio.ImageBuf(sys.argv[1]))
# camera-facing discs (Karma's point_style 0) are meshes built by the delegate: the same silhouette, the same blur
style = 'int primvars:karma:object:point_style = 0 (interpolation = "constant")'
prims = f'over "World"\n{{\n    over "sampled"\n    {{\n        {style}\n    }}\n    over "velocity"\n    {{\n        {style}\n    }}\n}}\n'
img, _, _ = variant.render(HERE, "", "discs", prims=prims, frame=2)
check("discs", img)
print("M06_motionblur_points OK")
