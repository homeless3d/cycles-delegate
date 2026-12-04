# hython check: lights that are visible to the camera are opaque. Karma 21 and 22 give the same numbers (the same scene without the explicit
# Cryptomatte layers, which only this delegate needs); 4 x 4 pixel means:
#              C             alpha  CL   C<RD>L  depth    N
#   rect_front 8             1      8    0       18       (0, 0, 1)
#   rect_back  0 (black)     1      0    0       18       (0, 0, -1)    a single sided light seen from behind
#   disk_front 8             1      8    0       18       (0, 0, 1)
#   disk_back  8             1      8    0       18       (0, 0, -1)    a two sided light seen from behind
#   sphere     8             1      8    0       16.57    (0, 0, 0.95)  the mean over the block, on the front of the sphere
#   floor      .19           1      0    .188    20       (0, 0, 1)
# Cryptomatte: a light has no entry in the object layers (id 0, coverage 0, not in the manifest) and is `defaultshader` in the material layers.
# Cycles lets camera rays through a light (it adds the emission and the ray goes on to the floor): light.cpp puts a black card behind a rect or
# disk light and a black sphere just inside a sphere light, seen by camera rays only.
# Not as Karma: N on the back of a light. Karma's points away from the camera, Cycles' pass always faces the viewer, so it is (0, 0, 1) here.
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import header, read_layers

layers, _ = read_layers(sys.argv[1])
h, w = layers["C"].shape[:2]
assert (h, w) == (96, 96), (h, w)
at = dict(rect_front=(-6, 6), rect_back=(6, 6), disk_front=(-6, -6), disk_back=(6, -6), sphere=(0, 0), floor=(0, -9), lit=(6, 3))


def mean(name, where):
    x, y = at[where]
    px, py = int((x / 24 + 0.5) * w), int((0.5 - y / 24) * h)
    v = layers[name]
    return v[py - 2:py + 2, px - 2:px + 2].reshape(-1, v.shape[2]).mean(axis=0)


def close(got, expect, tol, label):
    expect = np.array(expect, dtype=float)
    assert np.all(np.abs(got - expect) <= tol), f"{label}: got {got}, expected {expect}"


for where, c, cl in (("rect_front", 8, 8), ("rect_back", 0, 0), ("disk_front", 8, 8), ("disk_back", 8, 8), ("sphere", 8, 8)):
    close(mean("C", where), (c, c, c, 1), 0.05, f"C on {where}")
    close(mean("cl", where)[:3], (cl, cl, cl), 0.05, f"CL on {where}")
    close(mean("dd", where)[:3], (0, 0, 0), 0.02, f"nothing of the floor behind {where}")
for where in ("rect_front", "rect_back", "disk_front", "disk_back"):
    close(mean("depth", where), (18,), 0.05, f"depth on {where}")
close(mean("depth", "sphere"), (16.569,), 0.05, "depth on the front of the sphere")
close(mean("N", "rect_front"), (0, 0, 1), 0.01, "N on a light facing the camera")
close(mean("N", "sphere"), (0.003, -0.004, 0.954), 0.05, "N of the sphere")

# the rest of the image is what it was
close(mean("C", "floor"), (0.19, 0.19, 0.19, 1), 0.03, "floor")
close(mean("depth", "floor"), (20,), 0.01, "floor depth")
close(mean("dd", "lit")[:3], (0.539,) * 3, 0.06, "the floor lit by the light seen from behind")

# Cryptomatte: no object entry, the material of a light is Karma's `defaultshader`
head = header(sys.argv[1])
objects = json.loads(head["cryptomatte/3ae39a5/manifest"])
materials = json.loads(head["cryptomatte/be359d6/manifest"])
assert objects == {"/World/floor": "7d36650d"}, objects
assert materials == {"/World/M/grey": "5c7fc862", "defaultshader": "69c274f0"}, materials
default_id = struct.unpack("<f", struct.pack("<I", 0x69C274F0))[0]
for where in ("rect_front", "rect_back", "disk_back", "sphere"):
    x, y = at[where]
    px, py = int((x / 24 + 0.5) * w), int((0.5 - y / 24) * h)
    assert layers["CryptoObject00"][py, px, 1] == 0, f"no object entry on {where}: {layers['CryptoObject00'][py, px]}"
    material = layers["CryptoMaterial00"][py, px]
    assert material[0] == np.float32(default_id) and abs(material[1] - 1) < 0.01, f"material on {where}: {material}"
print("M07_visible_lights OK")
