# hython check: light path expression AOVs, authored like Karma's Standard AOVs (sourceType lpe) and mapped to
# Cycles' light passes. Left: a 0.8 floor beside a red wall (edge-on, x = 0) under a 0.5 dome: direct light plus red
# bounce light. Right, upper: rough metal (glossy). Right, lower: an emitter (1, 0.5, 0.25).
# Expected values are mean pixel values over boxes, measured with Karma on this scene:
#   floor far:  C (.371 .336 .336)  direct diffuse .330  indirect (.039 .005 .005)  albedo .79
#   floor near: C (.313 .239 .239)  direct diffuse .228  indirect (.084 .011 .011)
#   metal:      C (.424 .402 .402)  direct glossy .399  glossy albedo 1.0 (Cycles' base colour: 0.9)
#   emitter:    C (1.002 .502 .252) direct emission (1 .5 .25)
# Tolerances are wide where the models differ (indirect light: Cycles bounces further than Karma's defaults).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, _ = read_layers(sys.argv[1])
boxes = {"floorfar": (2, 6, 10, 22), "floornear": (13, 15, 10, 22), "metal": (20, 28, 4, 12), "glow": (20, 28, 20, 28)}

def mean(name, box):
    x0, x1, y0, y1 = boxes[box]
    return layers[name][y0:y1, x0:x1, :3].reshape(-1, 3).mean(axis=0)

def close(got, expect, rel, label, floor=0.01):
    expect = np.array(expect, dtype=float)
    assert np.all(np.abs(got - expect) <= np.maximum(rel * np.abs(expect), floor)), f"{label}: got {got}, expected {expect}"

close(mean("C", "floorfar"), (0.371, 0.336, 0.336), 0.08, "C floor far")
close(mean("C", "metal"), (0.424, 0.402, 0.402), 0.08, "C metal")
close(mean("C", "glow"), (1.002, 0.502, 0.252), 0.03, "C emitter")
close(mean("directdiffuse", "floorfar"), (0.330,) * 3, 0.06, "direct diffuse far")
close(mean("directdiffuse", "floornear"), (0.228,) * 3, 0.06, "direct diffuse near")
close(mean("directemission", "glow"), (1.0, 0.5, 0.25), 0.02, "direct emission")
close(mean("albedo", "floorfar"), (0.79,) * 3, 0.03, "diffuse albedo")
close(mean("directglossyreflection", "metal"), (0.399,) * 3, 0.1, "direct glossy")
assert mean("albedoglossyreflection", "metal")[0] > 0.85, "glossy albedo of the metal"

# indirect light is red bounce from the wall, stronger near it
far, near = mean("indirectdiffuse", "floorfar"), mean("indirectdiffuse", "floornear")
for ind in (far, near):
    assert ind[0] > 5 * ind[1] and ind[0] > 0.02, f"indirect diffuse should be red: {ind}"
assert near[0] > far[0], "bounce light grows towards the wall"
assert mean("indirectdiffuse", "metal").max() == 0 and mean("directdiffuse", "glow").max() == 0

# combined = direct + indirect, and the beauty is the sum of its parts (nothing else lights this scene)
for box in boxes:
    parts = mean("directdiffuse", box) + mean("indirectdiffuse", box)
    close(mean("combineddiffuse", box), parts, 1e-3, f"combined diffuse {box}", floor=1e-3)
    total = (mean("combineddiffuse", box) + mean("combinedglossyreflection", box) + mean("directemission", box))
    close(mean("C", box), total, 0.03, f"beauty = sum of parts {box}", floor=0.005)
print("M07_lpe OK")
