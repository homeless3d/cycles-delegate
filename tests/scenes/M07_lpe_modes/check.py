# hython check: light path expressions of Karma's Standard AOVs that Cycles has no single pass for. Orthographic, 2.667 px
# per unit; a floor lit by a `key` sphere light (and a `fill` dome and visible rect light), a red ball casting a shadow,
# a subsurface sphere and a coated sphere. Expected values are box means measured with Karma 22 (Karma 21 agrees within noise).
#   visible lights `CL`        Karma 7.80 on the light, Cycles' emission pass 8.0 (it also holds emissive geometry)
#   `sss` C<TD>.*L              all of the light of a subsurface sphere in Karma; here the diffuse light times the subsurface weight.
#                               The Principled model is dimmer than Karma's in green and blue (M4): 0.75 / 0.32 / 0.23 against 0.79 / 0.45 / 0.29
#   `coat` C<...'coat'>.*L      Karma 0.016 (the coat's highlight only); here the glossy light times the coat weight: 0.079 (it includes
#                               the base specular, which Cycles' pass cannot tell from the coat). Checked as "only on the coated sphere"
#   closure per light group    key_dd 0.841 (Cycles 0.87), fill_dd 0.071 (0.073): the closure pass of the light group (core patch 0009); it was the group's image times the share of the diffuse
# `unoccluded;` / `shadow;` are asserted in M07_unoccluded. NOT checked: `holdout;`. A light that is visible to the camera is opaque in
# Karma (diffuse 0.04 on the light's box); Cycles lets camera rays through it, so the delegate puts a black card behind the light that
# only the camera sees (light.cpp, syncCard): the box then has no diffuse light (the floor behind it was 1.6).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, _ = read_layers(sys.argv[1])
boxes = {"lit": (43, 47, 30, 34), "shadow": (11, 15, 27, 31), "sss": (41, 45, 41, 45), "coat": (19, 23, 43, 47),
         "light": (51, 55, 9, 13), "occ": (22, 26, 20, 24), "far": (2, 6, 55, 59)}

def mean(name, box):
    x0, x1, y0, y1 = boxes[box]
    return layers[name][y0:y1, x0:x1, :3].reshape(-1, 3).mean(axis=0)

def close(got, expect, rel, label, floor=0.01):
    expect = np.array(expect, dtype=float)
    assert np.all(np.abs(got - expect) <= np.maximum(rel * np.abs(expect), floor)), f"{label}: got {got}, expected {expect}"

close(mean("C", "lit"), (0.936, 0.926, 0.925), 0.04, "C lit")
close(mean("C", "shadow"), (0.074, 0.071, 0.071), 0.1, "C shadow")
close(mean("C", "occ"), (0.899, 0.258, 0.258), 0.05, "C ball")
close(mean("C", "far"), (0.166, 0.166, 0.166), 0.05, "C far")
close(mean("dd", "lit"), (0.912,) * 3, 0.04, "direct diffuse lit")
close(mean("dd", "shadow"), (0.070,) * 3, 0.1, "direct diffuse shadow")
close(mean("id", "lit"), (0.024, 0.014, 0.013), 1.0, "indirect diffuse", floor=0.02)

# visible lights
close(mean("cl", "light"), (7.804,) * 3, 0.05, "visible light")
close(mean("dd", "light"), (0.0,) * 3, 1.0, "the light hides the floor behind it", floor=0.06)
close(mean("C", "light"), (7.9,) * 3, 0.06, "the light is opaque")
assert mean("cl", "lit").max() == 0 and mean("cl", "sss").max() == 0 and mean("cl", "far").max() == 0, "CL only on the light"

# subsurface: all the light of the sphere, nothing elsewhere
sss = mean("sss", "sss")
close(sss, mean("C", "sss"), 0.04, "sss is the light of the sphere")
close(sss[:1], (0.787,), 0.1, "sss red against Karma 22")
for box in ("lit", "shadow", "coat", "occ", "far"):
    assert mean("sss", box).max() == 0, f"sss on {box}"

# coat: only on the coated sphere, and not more than the sphere's glossy light
coat = mean("coat", "coat")
assert 0.01 < coat.max() < 0.3, coat
for box in ("lit", "shadow", "sss", "occ", "far"):
    assert mean("coat", box).max() == 0, f"coat on {box}"

# a closure per light group: key lights the floor and the ball, fill (the dome) everything alike
close(mean("key_dd", "lit"), (0.841,) * 3, 0.07, "key direct diffuse lit")
assert mean("key_dd", "shadow").max() < 0.02, "no key light in the shadow"
close(mean("key_dd", "occ"), (0.785, 0.225, 0.225), 0.07, "key direct diffuse on the ball")
close(mean("fill_dd", "lit"), (0.071,) * 3, 0.1, "fill direct diffuse lit")
close(mean("fill_dd", "shadow"), (0.070,) * 3, 0.1, "fill direct diffuse in the shadow")
close(mean("fill_dd", "far"), (0.075,) * 3, 0.1, "fill direct diffuse far")
close(mean("key_dd", "lit") + mean("fill_dd", "lit"), mean("dd", "lit"), 0.06, "groups add up to the direct diffuse")
print("M07_lpe_modes OK")
