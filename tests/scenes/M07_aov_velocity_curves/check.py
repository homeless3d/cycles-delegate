# hython check: Karma's `velocity` AOV of curves and points that deform (Karma 21: measured on this scene). The velocity is the move of the point
# under the pixel over the shutter (one frame wide: last sample minus first, in world units) times the pixel's coverage, as Karma writes it
# premultiplied; so the values are compared divided by the alpha, where the alpha is high enough to trust the quotient.
#   tube_deform, ribbon_deform: the top point moves 2 units, the bottom one stays: 0.4 * (y + 2.5) along the curve (Karma: 0.2, 0.6, 1.0, 1.4, 1.8)
#   cubic_deform:                the points move 0, 0.33, 0.67, 1 along y from -2.5 to 2.5: about (y + 2.5) / 5 (Karma: 0.1, 0.3, 0.5, 0.7, 0.9)
#   tube_xform:                  the tube slides by its transform, 1 unit
#   tube_still:                  0
#   discs:                       a point drawn as a disc that moves 0.5 units along x
#   points:                      a point that moves 0.5 units and one that moves 1, along y
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
v, alpha = layers["velocity"], layers["C"][:, :, 3]
assert channels["velocity"] == ["velocity.x", "velocity.y", "velocity.z"], channels
assert v.shape[:2] == (128, 320), v.shape


def at(x, y, r=1):
    px, py = int(round(160 + 16 * x)), int(round(64 - 16 * y))
    a = alpha[py - r:py + r + 1, px - r:px + r + 1].mean()
    move = v[py - r:py + r + 1, px - r:px + r + 1].reshape(-1, 3).mean(0)
    return move, a


def per_coverage(x, y, r=1):
    move, a = at(x, y, r)
    assert a > 0.35, ("not covered", x, y, a)
    return move / a


for name, x, want in (("tube_deform", -8, lambda y: 0.4 * (y + 2.5)), ("ribbon_deform", -5, lambda y: 0.4 * (y + 2.5)),
                      ("cubic_deform", -2, lambda y: (y + 2.5) / 5)):
    for y in (-2, -1, 0, 1, 2):
        try:
            got = per_coverage(x, y)
        except AssertionError:
            assert y == 2 and name != "cubic_deform", (name, y)  # the swept top of a sliding tube is thin
            continue
        assert abs(got[0] - want(y)) < 0.12 and abs(got[1]) < 0.02 and abs(got[2]) < 0.02, (name, y, got, want(y))
for y in (-2, 0, 2):
    got = per_coverage(1, y)
    assert np.allclose(got, (1, 0, 0), atol=0.06), ("tube_xform", y, got)
    assert np.allclose(at(3.5, y)[0], 0, atol=1e-6), "tube_still"
move, a = at(5.3, 0, 2)
assert a > 0.9 and np.allclose(move / a, (0, 0.5, 0), atol=0.05), ("point, 0.5 units", move, a)
move, a = at(8.2, 0, 2)
assert a > 0.9 and np.allclose(move / a, (0, 1, 0), atol=0.05), ("point, 1 unit", move, a)
move, a = at(6.5, 3.3)
assert a > 0.9 and np.allclose(move / a, (0.5, 0, 0), atol=0.04), ("disc, 0.5 unit", move, a)
assert np.allclose(v[4:12, 4:12], 0, atol=1e-6), "background"
print("M07_aov_velocity_curves OK")
