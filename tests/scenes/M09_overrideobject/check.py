# hython check: Karma's default geometry settings and karma:global:overrideobject (scene.usda says what each object authors;
# tools/make_m9_settings_scenes.py). The settings: holdout "Matte", width scale 3, "Flat Ribbons", "Discs" (menu labels, as the
# Render Settings LOP authors them), render visibility "-primary"; overrideobject "*,^holdoutmode".
# Karma 22 (this scene, 32 spp):
#   alpha    s0 0.00 (fallback matte)  s1 1.00 (own holdout 0)  s3 1.00 (settings' rendervisibility ignored)
#            s4 1.00 (its own -primary reset: `*` matches Karma's internal rendermask / visibilitymask)
#   curves   coverage 0.37 / 0.37 (3 x 0.125; c1's own width scale 1 overridden), right/left 1.00 / 0.99 (flat ribbons)
#   points   right/left 0.99 / 1.00 (discs; p1's own spheres overridden). Round ones read 3 to 4 (M09_settings_layers)
# Variant: the Cycles tab's cycles:override_object = "width_scale" wins over Karma's pattern. Karma 22 with overrideobject "width_scale":
#   alpha s0 0, s1 1, s3 1, s4 0 (its own -primary stays); coverage 0.37 / 0.37; right/left c0 1.00, c1 3.49 (its own round curve),
#   p0 0.99, p1 4.09 (its own sphere)
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from m9settings import measure
from variant import render

m = measure(sys.argv[1])
assert m["s0 alpha"] < 0.05, f"s0 should be a matte (the settings' holdout): {m}"
for n in ("s1", "s3", "s4"):
    assert m[n + " alpha"] > 0.95, f"{n} should be visible: {m}"
for n in ("c0", "c1"):
    assert 0.33 < m[n + " coverage"] < 0.42, f"{n} should be 3 times as wide: {m}"
    assert 0.85 < m[n + " right/left"] < 1.15, f"{n} should be a flat ribbon: {m}"
for n in ("p0", "p1"):
    assert 0.85 < m[n + " right/left"] < 1.15, f"{n} should be a disc: {m}"

here = os.path.dirname(os.path.abspath(__file__))
render(here, 'string cycles:override_object = "width_scale"', "cycles_alias")
m = measure(os.path.join(here, "..", "..", "out", "M09_overrideobject", "variants", "cycles_alias.exr"))
assert m["s0 alpha"] < 0.05 and m["s4 alpha"] < 0.05, f"alias: s0 and s4 should be cut out: {m}"
assert m["s1 alpha"] > 0.95 and m["s3 alpha"] > 0.95, f"alias: s1 and s3 should be visible: {m}"
assert all(0.33 < m[n + " coverage"] < 0.42 for n in ("c0", "c1")), f"alias: both curves 3 times as wide: {m}"
assert 0.85 < m["c0 right/left"] < 1.15 and m["c1 right/left"] > 2.0, f"alias: c0 a flat ribbon, c1 its own round curve: {m}"
assert 0.85 < m["p0 right/left"] < 1.15 and m["p1 right/left"] > 2.0, f"alias: p0 a disc, p1 its own sphere: {m}"
print("M09_overrideobject OK")
