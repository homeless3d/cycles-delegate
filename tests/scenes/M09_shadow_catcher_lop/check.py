# hython check: the ground exactly as the Karma Shadow Catcher LOP authors it (Houdini 22): int
# primvars:karma:object:holdoutmode = 2, string primvars:karma:object:rendervisibility = "primary", and a standard surface
# with specular 0 on outputs:kma:surface only. The delegate reads the Karma names as aliases of its own attributes.
# Karma 22 (this scene, 128 spp; Blocks Lighting off = "primary" and on = "primary|shadow" give the same numbers here):
#   lit ground      C 0 0 0 0           shadow 0.01
#   next to ball    C 0 0 0 0           shadow 0.42
#   red ball        C (0.99 0.13 0.13, alpha 1)    chrome reflecting the ground  C 0.36
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers
from m9props import box_mean, over_prim, render_layers

BOX = dict(lit=(0, 128, 72, 96), umbra=(56, 72, 40, 56), ball=(20, 40, 24, 40), chrome=(88, 104, 24, 32))
m = lambda L, name, box: box_mean(L, name, BOX[box])
# The chrome box holds the sun's glint in one pixel (about 200: a 1 degree sun in a mirror; Karma 22 draws it at the same pixel, about 3,
# its samples being clamped to its colour limit), so the box is read with the beauty cut at 1.


def check(layers, label):
    lit, umbra = m(layers, "C", "lit"), m(layers, "C", "umbra")
    assert lit.max() < 0.005 and umbra.max() < 0.02, f"{label}: the catcher is cut out of the image: {lit} {umbra}"
    assert np.allclose(m(layers, "C", "ball"), (0.99, 0.13, 0.13, 1.0), atol=0.06), f"{label}: ball {m(layers, 'C', 'ball')}"
    chrome = box_mean({"C": np.minimum(layers["C"], 1)}, "C", BOX["chrome"])
    assert abs(chrome[0] - 0.36) < 0.05, f"{label}: chrome reflection {chrome}"
    assert m(layers, "shadow", "lit")[0] < 0.05, f"{label}: shadow on the lit ground {m(layers, 'shadow', 'lit')}"
    assert abs(m(layers, "shadow", "umbra")[0] - 0.42) < 0.12, f"{label}: shadow next to the ball {m(layers, 'shadow', 'umbra')}"


check(read_layers(sys.argv[1])[0], "primary")
# Blocks Lighting on
check(render_layers(HERE, "", "primary_shadow", prims=over_prim(
    "ground", '        string primvars:karma:object:rendervisibility = "primary|shadow" (interpolation = "constant")')), "primary|shadow")
print("M09_shadow_catcher_lop OK")
