# hython check: one render product with many render vars (the geometry of M07_aov_basic: left quad facing the camera at
# z = 0, right quad leaning away). husk writes a multi-part EXR with one part per var; the delegate hands it a buffer per
# var. Checks the part names, channel names, pixel formats and values for every data type: color4f (C, half),
# float (depth, 32 bit), point3f (P), normal3f (N, half), float3 (UV, half), int (primid and `int` format: unsigned
# integers in the file), an int var with `float` format (samples), a channel prefix and lower case colour channels (albedo).
# Karma writes the same parts, names and formats for this scene (it was rendered once to compare).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import formats, read_layers

layers, channels = read_layers(sys.argv[1])
fmt = formats(sys.argv[1])
assert list(layers) == ["C", "depth", "P", "N", "UV", "primid", "samples", "albedo"], list(layers)
assert channels["C"] == ["R", "G", "B", "A"] and channels["depth"] == ["depth.Z"], channels
assert channels["P"] == ["P.x", "P.y", "P.z"] and channels["N"] == ["N.x", "N.y", "N.z"], channels
assert channels["UV"] == ["UV.R", "UV.G", "UV.B"] and channels["primid"] == ["primid.Z"], channels
assert channels["albedo"] == ["alb.r", "alb.g", "alb.b"], channels["albedo"]
assert fmt["C"] == "half" and fmt["N"] == "half" and fmt["UV"] == "half", fmt
assert fmt["depth"] == "float" and fmt["P"] == "float" and fmt["samples"] == "float", fmt
assert fmt["primid"] == "uint", fmt

left, right = (4, 16), (24, 16)   # (x, y) of pixels on each quad
def at(name, p):
    return layers[name][p[1], p[0]]

assert np.allclose(at("C", left), (0.25, 0.25, 0.25, 1), atol=0.01)
assert np.allclose(at("depth", left), 20.0, atol=0.01) and np.allclose(at("depth", right), 22.0625, atol=0.01)
assert np.allclose(at("P", right), (2.125, -0.125, -2.0625), atol=0.01)
assert np.allclose(at("N", right), (0.4472, 0, 0.8944), atol=0.002)
assert np.allclose(at("UV", left)[:2], (0.28125, 0.484375), atol=0.002) and at("UV", left)[2] == 0
assert at("primid", left)[0] == 0 and at("primid", right)[0] == 1 and layers["primid"].dtype.kind in "uif"
assert np.allclose(at("samples", left), 16, atol=0.01)
assert np.allclose(at("albedo", right), 0.5, atol=0.002)
print("M07_multichannel_exr OK")
