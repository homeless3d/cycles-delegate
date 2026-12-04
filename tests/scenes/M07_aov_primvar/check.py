# hython check: primvar AOVs (render vars with sourceType `primvar`). Two quads, 4 px per unit: "left" x -4..-1 and
# "right" x 1..4 with the background between. `tint` is a constant colour primvar per quad, (1, 0, 0) and (0, 0.5, 1),
# `ramp` goes from 0 to 1 over the quad's width (vertex interpolation), `st` is the texture coordinate pair.
# Karma gives the same on this scene (tint (1, 0, 0), ramp 0.554 and st (0.554, 0.484, 0) at pixel (6, 16));
# the background is 0. The delegate writes them through an AOV Output node it adds to every material.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
assert list(layers) == ["C", "tint", "ramp", "st"], list(layers)
assert channels["tint"] == ["tint.R", "tint.G", "tint.B"] and channels["ramp"] == ["ramp.Z"], channels

def at(name, px, py=16):
    return layers[name][py, px]

for px in (3, 6, 9):
    assert np.allclose(at("tint", px), (1, 0, 0), atol=0.01), (px, at("tint", px))
for px in (21, 25, 29):
    assert np.allclose(at("tint", px), (0, 0.5, 1), atol=0.01), (px, at("tint", px))
for px in (13, 15, 16):
    assert np.allclose(at("tint", px), 0, atol=1e-4) and at("ramp", px)[0] == 0, "background"

for px in (3, 6, 9):    # left quad: u = (x + 4) / 3
    x = (px + 0.5 - 16) / 4
    assert abs(at("ramp", px)[0] - (x + 4) / 3) < 0.03, (px, at("ramp", px))
    assert np.allclose(at("st", px)[:2], ((x + 4) / 3, (4 - 0.125) / 8), atol=0.03), (px, at("st", px))
for px in (21, 25, 29):  # right quad: u = (x - 1) / 3
    x = (px + 0.5 - 16) / 4
    assert abs(at("ramp", px)[0] - (x - 1) / 3) < 0.03, (px, at("ramp", px))
assert np.allclose(at("st", 6)[2], 0)
# the beauty is not disturbed by the AOV outputs: 0.25 (0.5 grey under a 0.5 dome)
assert abs(layers["C"][6:26, 3:10, :3].mean() - 0.25) < 0.015 and at("C", 15)[3] == 0
print("M07_aov_primvar OK")
