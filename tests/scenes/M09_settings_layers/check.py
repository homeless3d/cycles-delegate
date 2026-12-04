# hython check: the RenderSettings prim composed from two layers (settings_karma.usda: the Karma Render Settings LOP defaults of
# Houdini 22 plus holdout "Matte", width scale 3 and overrideobject "*"; the scene's layer: overrideobject "width_scale" and
# "Discs"), and a second RenderSettings prim (/Render/other) that is not the stage's and must change nothing.
# Karma 22 (this scene, 32 spp):
#   alpha    s0 0.00 (fallback matte)  s1 0.00 (its own 1)  s3 1.00 (its own 0; "*" no longer applies)  s4 0.00 (its own -primary)
#   curves   coverage 0.37 / 0.37 (c1's own 1 overridden), right/left 3.42 / 3.50 (round: the LOP's "Rounded Curves")
#   points   right/left 0.99 (p0: the scene layer's discs) / 4.09 (p1: its own spheres; point style is not overridden)
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from m9settings import measure

m = measure(sys.argv[1])
for n in ("s0", "s1", "s4"):
    assert m[n + " alpha"] < 0.05, f"{n} should be cut out: {m}"
assert m["s3 alpha"] > 0.95, f"s3 should be visible (its own holdout 0 wins once the override is gone): {m}"
for n in ("c0", "c1"):
    assert 0.33 < m[n + " coverage"] < 0.42, f"{n} should be 3 times as wide: {m}"
    assert m[n + " right/left"] > 2.0, f"{n} should be a round tube: {m}"
assert 0.85 < m["p0 right/left"] < 1.15, f"p0 should be a disc: {m}"
assert m["p1 right/left"] > 2.0, f"p1 should be a sphere: {m}"
print("M09_settings_layers OK")
