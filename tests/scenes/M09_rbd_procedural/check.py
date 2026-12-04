# hython check: a real Houdini Procedural: RBD (scene.usda; tools/make_m9_procedural_scenes.py). husk runs it before the render for any
# delegate, so the pieces must be where the simulation points put them, not at rest: piece0 (rest x = -2) moved to x = -4, y = 1.5 (the
# points' P plus the rest offset, pivot 0), piece1 (rest x = 2) turned 45 degrees about z, centre (3.414, -0.086). Measured with Karma 22
# (this scene, 16 spp): alpha 1 at both centres, 0.55 from piece1's centre along x and y, 0 at a square corner (0.45, 0.45: the piece is a diamond)
# and at both rest positions; covered area 2.37 square units (two unit faces; Karma's alpha is about one pixel wider at the edges, the
# delegate gives 2.00).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

layers = read_layers(sys.argv[1])[0]
A = next(iter(layers.values()))[:, :, 3]
alpha = lambda x, y: A[int(64 - 16 * y), int(96 + 16 * x)]
for name, (x, y) in {"piece0": (-4, 1.5), "piece0 corner": (-4.4, 1.1), "piece1": (3.414, -0.086),
                     "piece1 along x": (3.964, -0.086), "piece1 along y": (3.414, 0.464)}.items():
    assert alpha(x, y) > 0.95, f"{name}: alpha {alpha(x, y)}, the procedural's pieces are not where the simulation put them"
for name, (x, y) in {"piece1 square corner": (3.864, 0.364), "rest 0": (-2, 0), "rest 1": (2, 0)}.items():
    assert alpha(x, y) < 0.05, f"{name}: alpha {alpha(x, y)}"
area = A.sum() / 256
assert 1.9 < area < 2.45, f"covered area {area}, expected two unit faces"
print("M09_rbd_procedural OK")
