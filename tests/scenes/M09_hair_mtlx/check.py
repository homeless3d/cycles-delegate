# hython check: MaterialX's Chiang hair BSDF (ND_chiang_hair_bsdf through ND_surface, rendered by Karma 22, not by 21) and its
# helper nodes, and kma_fur_2. Same patch and regions as M09_hair_shading; Karma 22 values are the mean colour of the strands in the
# same scene with the input changed.
# Cycles' Chiang model is brighter than Karma's ND_chiang_hair_bsdf at the same absorption coefficient (Karma 0.1045 at 0, 0.072 at 1.6,
# Cycles 0.35 and 0.083), so the delegate takes max(3 a, 0.6 + 1.8 a) per channel, fitted to Karma 22 (0, 0.05 to 0.3: within 3 percent;
# before, three times the absorption, a coefficient of 0.05 was 0.20 in Cycles against Karma's 0.10). Roughness (0.01, 0.01) is darker in
# Karma and has little effect in Cycles (not asserted). The graph of helper nodes is MaterialX's simple hair shader: melanin
# absorption (deon_hair_absorption_from_melanin) and chiang_hair_roughness (longitudinal, azimuthal 0.3) into the BSDF.
# kma_fur_2: medulla_radius 0 is kma_hair (Cycles and Karma); the medulla brightens the strands (Karma 22 is 0.203 0.151 0.101 at radius
# 0.5 against 0.131 0.103 0.084, about 50 percent brighter on red; the medulla itself is checked in M09_fur_medulla).
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9hair import compare, region, variant
from m9props import over_prim, over_prims, render_layers

SHADING = os.path.normpath(os.path.join(HERE, "..", "M09_hair_shading"))
HELPERS = over_prims(("M/h", "", """        over "ch"
        {
            vector3f inputs:absorption_coefficient.connect = </World/M/h/melanin.outputs:absorption>
            float2 inputs:roughness_R.connect = </World/M/h/rough.outputs:roughness_R>
            float2 inputs:roughness_TT.connect = </World/M/h/rough.outputs:roughness_TT>
            float2 inputs:roughness_TRT.connect = </World/M/h/rough.outputs:roughness_TRT>
        }
        def Shader "melanin"
        {
            uniform token info:id = "ND_deon_hair_absorption_from_melanin"
            float inputs:melanin_concentration = 0.5
            float inputs:melanin_redness = 0.5
            vector3f outputs:absorption
        }
        def Shader "rough"
        {
            uniform token info:id = "ND_chiang_hair_roughness"
            float inputs:longitudinal = 0.3
            float inputs:azimuthal = 0.3
            float2 outputs:roughness_R
            float2 outputs:roughness_TT
            float2 outputs:roughness_TRT
        }"""))

CH = "M/h/ch"
KARMA = {
    "absorption 0.6 1.2 2.4": ("", (0.078, 0.073, 0.071)),
    "absorption 0.2 0.4 0.8": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.2, 0.4, 0.8)"), (0.089, 0.082, 0.076)),
    "absorption 1.2 2.4 4.8": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (1.2, 2.4, 4.8)"), (0.073, 0.071, 0.071)),
    "absorption 0": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0, 0, 0)"), (0.1045, 0.1045, 0.1045)),
    "absorption 0.05": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.05, 0.05, 0.05)"), (0.0999, 0.0999, 0.0999)),
    "absorption 0.1": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.1, 0.1, 0.1)"), (0.0945, 0.0945, 0.0945)),
    "absorption 0.2": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.2, 0.2, 0.2)"), (0.088, 0.088, 0.088)),
    "absorption 0.4": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.4, 0.4, 0.4)"), (0.082, 0.082, 0.082)),
    "absorption 0.8": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.8, 0.8, 0.8)"), (0.075, 0.075, 0.075)),
    "roughness 0.4": (over_prim(CH, "        vector3f inputs:absorption_coefficient = (0.2, 0.4, 0.8)\n        float2 inputs:roughness_R = (0.4, 0.4)"),
                      (0.097, 0.091, 0.085)),
    "ior 1.9": (over_prim(CH, "        float inputs:ior = 1.9"), (0.079, 0.074, 0.072)),
    "cuticle 0.6": (over_prim(CH, "        float inputs:cuticle_angle = 0.6"), (0.080, 0.075, 0.073)),
    "helper nodes": (HELPERS, (0.096, 0.088, 0.078)),
}

layers, _ = read_layers(sys.argv[1])
base = region(layers)
assert 0.75 < base[3] < 0.85, f"coverage of the strands: {base[3]:.3f}, Karma 22 0.80"
rows = {}
for name, (prims, karma) in KARMA.items():
    rows[name] = (region(layers) if not prims else variant(HERE, "x_" + name.replace(" ", "_"), prims=prims), karma)
bad = compare(rows, rtol=0.20, atol=0.02)

# kma_fur_2 (on the kma_hair scene): medulla 0 is kma_hair, and the medulla brightens the red as in Karma
plain = region(render_layers(SHADING, "", "fur_plain"))
fur0 = variant(SHADING, "fur_0", shader="kma_fur_2", medulla_radius=0.0)
fur5 = variant(SHADING, "fur_5", shader="kma_fur_2", medulla_radius=0.5)
print("kma_hair", plain[:3], "kma_fur_2 medulla 0", fur0[:3], "medulla 0.5", fur5[:3])
if not np.allclose(plain[:3], fur0[:3], atol=0.004):
    bad.append(f"kma_fur_2 with medulla 0 is {fur0[:3]}, kma_hair {plain[:3]}")
if not 1.3 < fur5[0] / fur0[0] < 1.7:
    bad.append(f"the medulla should brighten the red about 1.5 times: {fur5[:3]} against {fur0[:3]}")
assert not bad, "\n".join(bad)
print("M09_hair_mtlx OK")
