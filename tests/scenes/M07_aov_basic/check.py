# hython check: Karma's standard AOVs (render vars written like the Karma Render Settings LOP does)
# on two quads, 4 px per unit: "left" faces the camera at z = 0, "right" leans away, z = -1 - x/2
# (normal (0.447, 0, 0.894)); camera at z = 20, a 0.5 dome lights both (0.5 grey, so C = 0.25).
# `primid` is the face inside the prim, 0 for both single-face quads (Karma 21 and 22; Hydra's prim index is `ray:hdprim`, see
# M07_aov_camera). Expected values are analytic; each one was also measured with Karma (calibration notes in
# docs/features.md): depth, P, N, UV agree, Karma's `primarysamples` is its own adaptive count.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
want = ["C", "depth", "P", "N", "UV", "primid", "albedo", "primarysamples"]
assert list(layers) == want, f"layers {list(layers)}"
assert channels["P"] == ["P.x", "P.y", "P.z"] and channels["depth"] == ["depth.Z"], channels

def at(name, px, py):
    return layers[name][py, px]

def close(got, expect, tol, label):
    assert np.allclose(got, expect, atol=tol), f"{label}: got {got}, expected {expect}"

# pixel centre (px, py) -> x = (px + 0.5 - 16) / 4, y = (16 - py - 0.5) / 4
for name, px, py, depth, p, n, uv, prim in [
    ("left", 4, 16, 20.0, (-2.875, -0.125, 0.0), (0, 0, 1), (0.28125, 0.484375), 0),
    ("right", 24, 16, 22.0625, (2.125, -0.125, -2.0625), (0.4472, 0, 0.8944), (0.53125, 0.484375), 0),
]:
    close(at("C", px, py), (0.25, 0.25, 0.25, 1.0), 0.01, name + " C")
    close(at("depth", px, py), depth, 0.01, name + " depth")
    close(at("P", px, py), p, 0.01, name + " P")
    close(at("N", px, py), n, 0.005, name + " N")
    close(at("UV", px, py), (uv[0], uv[1], 0.0), 0.01, name + " UV")
    close(at("primid", px, py), prim, 1e-6, name + " primid")
    close(at("albedo", px, py), (0.5, 0.5, 0.5), 0.005, name + " albedo")
    close(at("primarysamples", px, py), 16, 0.01, name + " samples")
print("M07_aov_basic OK")
