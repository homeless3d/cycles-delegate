# hython check: the Karma Procedural LOP's `file` and `vdbiso` points (scene.usda; tools/make_m9_procedural_scenes.py, Houdini 21). Each
# point gets the geometry of its file, moved to the point and turned by its `orient`, with the material bound to the points; `vdbiso` is
# the iso-surface of the first VDB of the file only. Karma 21 and 22 give the same image (32 spp). Measured with Karma 22:
#   probe (x, y)       what                         Karma 22 (r, alpha)   Cycles
#   (-4, 1.5)          coarse sphere, no N (flat)   0.751 1               0.783
#   (0, 1.5)           coarse sphere with N         0.802 1               0.799
#   (4, 1.5)           box turned 45 degrees        0.789 1               0.802
#   (-4.6, -2)         vdbiso: first grid (sphere)  0.759 1               0.750
#   (-4, -1.4)         vdbiso: second grid (box)    0     0               0
#   (-0.6, -2), (0, -1.4)  file of the VDB: both    0.808 / 0.802 1       0.750 / 0.801
#   (4, -2)            OBJ torus                    0.786 1               0.772
#   (5.6, 1.5), (4, 0.2)   outside the turned box   0     0               0
# Outlines (alpha > 0.5, pixels from the cell centre, x0 x1 y0 y1) of Karma 22 below: Cycles' are one pixel smaller on each side (Karma's
# pixel filter is wider, as in the other scenes). Normals (the `normal` AOV): the share of neighbouring fully covered pixels with the same
# normal is high on flat polygons (Karma 0.66 sphere without N, 1.0 box, 0.66 torus; Cycles 0.37, 1.0, 0.47: its normals are filtered
# across facet edges) and about 0 on smooth ones (Karma 0.01 sphere with N, 0.08 vdbiso; Cycles 0).
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

layers = read_layers(sys.argv[1])[0]
C, N = layers["C"], layers["normal"]
assert C.shape[:2] == (128, 192)

PROBES = {(-4, 1.5): 0.751, (0, 1.5): 0.802, (4, 1.5): 0.789, (-4.6, -2): 0.759, (-4, -1.4): None, (-0.6, -2): 0.808,
          (0, -1.4): 0.802, (4, -2): 0.786, (5.6, 1.5): None, (4, 0.2): None}
for (x, y), red in PROBES.items():
    cx, cy = int(round(96 + 16 * x)), int(round(64 - 16 * y))
    r, g, b, a = C[cy - 2:cy + 2, cx - 2:cx + 2, :].reshape(-1, 4).mean(axis=0)
    if red is None:
        assert a < 0.01, f"({x}, {y}) should be empty: alpha {a}"
        continue
    assert a > 0.99, f"({x}, {y}) should be covered: alpha {a}"
    assert abs(r - red) < 0.07 and g < 0.2 * r and abs(g - b) < 0.02, f"({x}, {y}) colour {r, g, b}, Karma 22 red {red}"

OUTLINES = {(-4, 1.5): (-17, 16, -17, 16), (0, 1.5): (-16, 16, -16, 15), (4, 1.5): (-12, 11, -12, 11), (-4, -2): (-18, -2, -8, 8),
            (0, -2): (-19, 6, -17, 8), (4, -2): (-25, 24, -9, 8)}
SAME = {(-4, 1.5): "flat", (0, 1.5): "smooth", (4, 1.5): "flat", (-4, -2): "smooth", (4, -2): "flat"}
for (x, y), karma in OUTLINES.items():
    cx, cy = int(96 + 16 * x), int(64 - 16 * y)
    cell = C[cy - 28:cy + 28, cx - 30:cx + 30, 3]
    ys, xs = np.nonzero(cell > 0.5)
    box = (xs.min() - 30, xs.max() - 30, ys.min() - 28, ys.max() - 28)
    worst = max(abs(int(a) - b) for a, b in zip(box, karma))
    assert worst <= 2, f"({x}, {y}) outline {box}, Karma 22 {karma}"
    if (x, y) in SAME:
        full = cell > 0.999
        pairs = full[:, :-1] & full[:, 1:]
        n = N[cy - 28:cy + 28, cx - 30:cx + 30, :3]
        same = float(((n[:, :-1] * n[:, 1:]).sum(-1)[pairs] > 0.9999).mean())
        if SAME[(x, y)] == "flat":
            assert same > 0.25, f"({x}, {y}) should be flat shaded: {same} of the neighbours share a normal"
        else:
            assert same < 0.05, f"({x}, {y}) should be smooth: {same} of the neighbours share a normal"
print("M09_karma_procedural_file OK")
