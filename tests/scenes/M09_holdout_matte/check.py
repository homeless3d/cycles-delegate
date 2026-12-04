# hython check: Holdout Mode "matte" (primvars:cycles:object:holdout_mode). The scene of M09_shadow_catcher with the
# ground as a matte. 128 x 96 px, regions as pixel boxes (x0, x1, y0, y1).
# Karma 22 (karma:object:holdoutmode 1, the same scene): the ground cuts a hole in the image (C = 0 0 0 0), objects keep
# their colour, and secondary rays still see the ground (the chrome ball reflects it: C 0.37). The reference for "unchanged"
# is this scene with the mode off.
# Karma leaves depth and N on the matte as they are without the holdout; so does Cycles since core patch 0006.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers
from m9props import box_mean, over_prim, render_layers

BOX = dict(lit=(0, 128, 72, 96), under=(56, 72, 40, 56), ball=(20, 40, 24, 40), chrome=(88, 104, 24, 32))
OFF = over_prim("ground", '        string primvars:cycles:object:holdout_mode = "none" (interpolation = "constant")')

layers, _ = read_layers(sys.argv[1])
m = lambda L, name, box: box_mean(L, name, BOX[box])
assert layers["C"].shape == (96, 128, 4)
lit = m(layers, "C", "lit")
assert lit[3] < 0.005 and lit[:3].max() < 0.005, f"the matte ground is cut out: {lit}"
assert m(layers, "C", "under")[3] < 0.02, "no shadow in the alpha of a matte"
assert m(layers, "C", "ball")[3] > 0.97, "objects keep their coverage"

off = render_layers(HERE, "", "mode_off", prims=OFF)
assert m(off, "C", "lit")[3] > 0.99, "with the mode off the ground is in the image"
assert np.allclose(m(layers, "C", "ball"), m(off, "C", "ball"), atol=0.06), "ball colour unchanged"
assert abs(m(layers, "C", "chrome")[0] - m(off, "C", "chrome")[0]) < 0.05, "the chrome still reflects the ground"

# Utility AOVs do not change, on the objects or on the matte itself (core patch 0006)
for name in ("depth", "N"):
    for box in ("ball", "lit"):
        got, ref = box_mean(layers, name, BOX[box]), box_mean(off, name, BOX[box])
        assert np.allclose(got, ref, atol=0.05), f"{name} of {box}: {got} against {ref} without the holdout"

# The shadow AOV (`holdouts;shadow;CDL`, the Background Plate LOP's holdout_shadow) of a matte. Karma 22 (this scene with
# karma:object:holdoutmode 1, and 2 for comparison): the matte has the shadow of a Background holdout, under the ball 0.431 (0.422)
# and next to it 0.598 (0.586), lit ground 0.015, and the same beauty. With the AOV bound the delegate makes the matte a shadow catcher.
SHADOW = '''def Scope "ShadowAov"
{
    def RenderProduct "product"
    {
        token productName = "out.exr"
        rel orderedVars = [</Render/C>, </Render/depth>, </Render/N>, </ShadowAov/shadow>]
    }
    def RenderVar "shadow" (
        prepend apiSchemas = ["KarmaRenderVarAPI", "HuskRenderVarAPI"]
    )
    {
        uniform token dataType = "color3f"
        custom token driver:parameters:aov:format = "color3h"
        custom string driver:parameters:aov:name = "shadow"
        uniform string sourceName = "holdouts;shadow;CDL"
        uniform token sourceType = "lpe"
    }
}
'''
BOX["next_to"] = (40, 56, 44, 56)
with_aov = render_layers(HERE, "rel products = </ShadowAov/product>", "shadow_aov", prims=SHADOW)
for box, karma in (("under", 0.431), ("next_to", 0.598), ("lit", 0.015)):
    got = box_mean(with_aov, "shadow", BOX[box])[0]
    assert abs(got - karma) <= max(0.1 * karma, 0.03), f"shadow AOV of the matte, {box}: {got:.3f}, Karma {karma}"
    print(f"matte shadow AOV {box}: {got:.3f} (Karma {karma})")
for box in ("lit", "under", "ball"):
    assert np.allclose(m(with_aov, "C", box), m(layers, "C", box), atol=0.03), f"beauty of {box} changed with the shadow AOV bound"
print("M09_holdout_matte OK")
