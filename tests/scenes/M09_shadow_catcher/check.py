# hython check: Holdout Mode "shadow_catcher" (primvars:cycles:object:holdout_mode on the ground). A red ball and a chrome
# ball over a ground that is a shadow catcher, sun and dome. 128 x 96 px, regions as pixel boxes (x0, x1, y0, y1).
# Karma 22 (karma:object:holdoutmode 2, the same scene, 128 spp):
#   lit ground           C alpha 0, rgb 0              shadow (holdouts;shadow;CDL) 0.01 - 0.02
#   under the red ball   C alpha 0, rgb 0              shadow 0.42 (0.24 - 0.66 over the region)
#   red ball             C (0.9 0.1 0.1, alpha 1)      chrome reflecting the ground C 0.36
# Cycles' shadow is the light lost over the whole hemisphere, not only the direct light, so it is checked by range and
# shape. The same render with the mode off is the reference for what the objects must keep (relative, not Karma's values).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers
from m9props import box_mean, over_prim, render_layers

BOX = dict(lit=(0, 128, 72, 96), umbra=(56, 72, 40, 56), ball=(20, 40, 24, 40), chrome=(88, 104, 24, 32))
OFF = over_prim("ground", '        string primvars:cycles:object:holdout_mode = "none" (interpolation = "constant")')
m = lambda L, name, box: box_mean(L, name, BOX[box])

layers, _ = read_layers(sys.argv[1])
C, shadow = (lambda b: m(layers, "C", b)), (lambda b: m(layers, "shadow", b)[0])

# the ground is cut out of the image, objects are not
assert C("lit")[3] < 0.005 and C("lit")[:3].max() < 0.005, f"lit ground should be empty: {C('lit')}"
assert C("umbra")[3] < 0.02 and C("umbra")[:3].max() < 0.02, f"shadowed ground should be empty too: {C('umbra')}"
assert C("ball")[3] > 0.97 and C("ball")[0] > 4 * C("ball")[1], f"the red ball stays: {C('ball')}"

# the shadow AOV: none on the lit ground, strong next to the ball
assert shadow("lit") < 0.05, f"no shadow on the lit ground: {shadow('lit')}"
assert 0.25 < shadow("umbra") < 0.8, f"shadow next to the ball: {shadow('umbra')}"

# nothing else changes: the objects look as they do with the ground as a normal object
off = render_layers(HERE, "", "mode_off", prims=OFF)
ref = lambda b: m(off, "C", b)
assert ref("lit")[3] > 0.99, "with the mode off the ground is in the image"
assert np.allclose(C("ball"), ref("ball"), atol=0.06), f"ball {C('ball')} against {ref('ball')}"
assert abs(C("chrome")[0] - ref("chrome")[0]) < 0.05, f"the chrome still reflects the ground: {C('chrome')} against {ref('chrome')}"

# cycles:shadow_catcher_alpha puts the shadow in the alpha; the lit ground stays empty
alpha = render_layers(HERE, "bool cycles:shadow_catcher_alpha = 1", "alpha")
assert m(alpha, "C", "umbra")[3] > 0.25, f"shadow in the alpha: {m(alpha, 'C', 'umbra')}"
assert m(alpha, "C", "lit")[3] < 0.1, f"lit ground stays transparent: {m(alpha, 'C', 'lit')}"
print("M09_shadow_catcher OK")
