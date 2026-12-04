# hython check: the Karma Procedural LOP's points (scene.usda; tools/make_m9_settings_scenes.py) render as spheres of `radius` and
# `color`. Karma 22 (this scene, 32 spp; radius from the alpha along the row through the centre, colour at the centre):
#   grey  r 1.00 / 1.50 / 0.50, colour 0.349 (each channel)    red r 0.75 (0.427, 0.03, 0.03)    blue r 1.00 (default) (0.03, 0.03, 0.435)
# Karma's default surface is darker than the delegate's (another gap), so colours are compared as hues and as grey / red (Karma 0.82).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

C = read_layers(sys.argv[1])[0]["C"]
SPHERES = {"grey 1": ((-4, 1.5), 1.0), "grey 1.5": ((0, 1.5), 1.5), "grey 0.5": ((4, -1.5), 0.5), "red": ((-2, -2), 0.75),
           "blue": ((4, 2), 1.0)}
colour = {}
for name, ((x, y), radius) in SPHERES.items():
    cx, cy = int(96 + 16 * x), int(64 - 16 * y)
    row = C[cy, :, 3] > 0.5
    right = next(i for i in range(cx, 192) if not row[i]) - cx
    left = cx - next(i for i in range(cx, -1, -1) if not row[i]) - 1
    assert abs((left + right) / 32 - radius) < 0.07, f"{name}: radius {(left + right) / 32}, expected {radius}"
    colour[name] = C[cy - 2:cy + 2, cx - 2:cx + 2, :3].reshape(-1, 3).mean(axis=0)
for name in ("grey 1", "grey 1.5", "grey 0.5"):
    c = colour[name]
    assert c.max() - c.min() < 0.02 * c.max(), f"{name} should be grey: {c}"
r, b = colour["red"], colour["blue"]
assert r[1] < 0.1 * r[0] and r[2] < 0.1 * r[0], f"red sphere {r}"
assert b[0] < 0.1 * b[2] and b[1] < 0.1 * b[2], f"blue sphere {b}"
ratio = colour["grey 1"][0] / r[0]
assert abs(ratio - 0.82) < 0.06, f"grey / red {ratio}, Karma 22 0.82"
print("M09_karma_procedural OK")
