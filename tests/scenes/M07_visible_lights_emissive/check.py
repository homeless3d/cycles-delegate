# hython check: `CL` and `C.*O` tell the lights the camera sees from emissive geometry. Karma 21 (measured on this scene): the visible rect light is 8 in
# `CL` and 0 in `C.*O`; the sphere whose material emits (4, 2, 1) is in `C.*O` and not in `CL`. Cycles' emission pass holds both: the delegate gives
# the objects a light group of their own and takes the geometry's emission off the total (`CL`), or reads it (`C.*O`).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, _ = read_layers(sys.argv[1])


def at(name, x, y):  # orthographic, 64 px over 24 units
    px, py = int(32 + x * 64 / 24), int(32 - y * 64 / 24)
    return layers[name][py - 1:py + 2, px - 1:px + 2, :3].reshape(-1, 3).mean(0)


assert np.allclose(at("cl", -7, 4), 8.0, atol=0.2), at("cl", -7, 4)
assert np.allclose(at("emit", -7, 4), 0.0, atol=1e-4), at("emit", -7, 4)
assert np.allclose(at("emit", 0, 4), (4, 2, 1), atol=0.1), at("emit", 0, 4)
assert np.allclose(at("cl", 0, 4), 0.0, atol=1e-4), at("cl", 0, 4)
assert np.allclose(at("C", 0, 4), (4, 2, 1), atol=0.1) and np.allclose(at("C", -7, 4), 8.0, atol=0.2)
assert np.allclose(at("cl", 0, -8), 0.0, atol=0.02) and np.allclose(at("emit", 0, -8), 0.0, atol=0.02), "the floor (Karma: a little indirect emission)"
print("M07_visible_lights_emissive OK")
