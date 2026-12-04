# hython check: Karma's `velocity` AOV (ray:velocity). A 4 x 4 quad slides 1 unit per frame along +x, the shutter reaches a quarter of a
# frame either side: Karma 21 and 22 write the move over the shutter, (0.5, 0, 0), on the quad and 0 on the quad that stands still.
# Karma clamps the interval to the stage's time samples (a render of the first sample, with shutter -0.5..0.5, gave 0.5 too). A third quad
# turns 10 degrees per frame about the origin: Karma writes the move of the point under the pixel, (-0.338, 0.360) over the block around
# (4, 4). Two quads deform, their right edge moving (Karma: the move of each point, in world space): `stretch` is scaled by 2 by its transform,
# (0.031, 0.25, 0.421) along its width, `stretch_subd` is a subdivision surface, (0.08, 0.248, 0.418). Karma 21 and 22 give the same numbers.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
v = layers["velocity"]
assert channels["velocity"] == ["velocity.x", "velocity.y", "velocity.z"], channels
slider = v[16:24, 18:24].reshape(-1, 3)
assert np.allclose(slider, (0.5, 0, 0), atol=0.02), slider.mean(0)
assert np.allclose(v[40:48, 44:52], 0, atol=1e-6), "the quad that stands still"
spinner = v[14:19, 46:51].reshape(-1, 3).mean(0)
assert np.allclose(spinner, (-0.338, 0.360, 0), atol=0.04), spinner
assert v[12, 50, 0] < v[20, 42, 0] - 0.1, "the move grows with the distance from the axis"
assert np.allclose(v[2, 2], 0, atol=1e-6), "background"


def at(x, y, r=1):
    px, py = int((x / 16 + 0.5) * v.shape[1]), int((0.5 - y / 16) * v.shape[0])
    return v[py - r:py + r, px - r:px + r].reshape(-1, 3).mean(0)


for x, want in ((-5.6, 0.031), (-4, 0.25), (-2.4, 0.421)):
    assert np.allclose(at(x, -3), (want, 0, 0), atol=0.02), ("stretch", x, at(x, -3))
for x, want in ((-1, 0.08), (0, 0.248), (1, 0.418)):
    assert np.allclose(at(x, -6.5), (want, 0, 0), atol=0.03), ("stretch_subd", x, at(x, -6.5))
print("M07_aov_velocity OK")
