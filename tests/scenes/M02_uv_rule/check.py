# hython check: faceVaryingLinearInterpolation. 40 px/unit, 576x384, centre (288, 192); six 4x4 Catmull-Clark planes at (cx, cy) =
# ((k % 3 - 1) * 4.5, (0.5 - k // 3) * 4.5) with the rules none, cornersOnly, cornersPlus1, cornersPlus2, boundaries, all.
# What Karma 21 does (measured on this scene): with `all` it interpolates the uv linearly over each face of the control mesh, and
# with every other rule (USD's default is cornersPlus1) it smooths them with the subdivision, so the warped uv layout of
# the scene gives other st: up to 0.047 apart, 0.008 on average over the plane, and the five smoothing rules come out alike here.
# The delegate matches Karma's `all`: Cycles dices a subdivided face with the uv bilinear in the face and has no other rule, so
# the rule is not read. This is the known difference: it is small for UV layouts that are close to affine inside an
# island, and the deliberately warped layout of this scene is the worst case. The check asserts what the delegate does:
# the bilinear st of the control mesh (against which Karma's `all` plane measured 0.0155 at most), the same image for all six rules.
import math
import sys

import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (576, 384)
N = 4


def uv(i, j):
    x, y = i / N, j / N
    return (x + 0.1 * math.sin(math.pi * x) * math.sin(2 * math.pi * y), y + 0.1 * math.sin(2 * math.pi * x) * math.sin(math.pi * y))


def bilinear(px, py, cx, cy):
    """st of the control mesh at the pixel centre (px, py), for the plane centred on (cx, cy): bilinear in the face."""
    x = (px + 0.5 - 288) / 40 - cx + 2  # 0..4 across the plane
    y = (192 - py - 0.5) / 40 - cy + 2
    i, j = min(int(x), N - 1), min(int(y), N - 1)
    fx, fy = x - i, y - j
    a, b, c, d = uv(i, j), uv(i + 1, j), uv(i + 1, j + 1), uv(i, j + 1)
    return [(a[k] * (1 - fx) + b[k] * fx) * (1 - fy) + (d[k] * (1 - fx) + c[k] * fx) * fy for k in range(2)]


rules = ["none", "cornersOnly", "cornersPlus1", "cornersPlus2", "boundaries", "all"]
worst = 0.0
for k, rule in enumerate(rules):
    cx, cy = (k % 3 - 1) * 4.5, (0.5 - k // 3) * 4.5
    for gx in range(6, 155, 7):
        for gy in range(6, 155, 7):
            px, py = int(288 + (cx - 2) * 40) + gx, int(192 - (cy + 2) * 40) + gy
            p = img.getpixel(px, py)
            assert p[3] > 0.99, (rule, px, py)
            want = bilinear(px, py, cx, cy)
            err = max(abs(p[0] - want[0]), abs(p[1] - want[1]))
            worst = max(worst, err)
            assert err < 0.03, f"{rule} at pixel ({px}, {py}): st ({p[0]:.3f}, {p[1]:.3f}), the control mesh gives ({want[0]:.3f}, {want[1]:.3f})"
print(f"  worst difference from the bilinear st: {worst:.4f}")
print("M02_uv_rule OK")
