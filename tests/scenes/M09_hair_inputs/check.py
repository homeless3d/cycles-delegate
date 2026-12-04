# hython check: the inputs of kma_hair that only change the strands' colour, and kma_melanin. Same patch and regions as
# M09_hair_shading, with melanin 0.5 as the base (Karma 22: 0.130 0.103 0.084). Karma 22 values are the mean colour of the
# strands in the same scene with the input changed (10 percent, or 0.01).
#   thicknessScale: scales the absorption (Cycles: 1 - (1 - melanin)^t as the melanin)
#   base: Karma's weight of the coloured lobes, saturating at about 0.3 (here an extra absorption); 0 leaves the white reflection
#   tint: multiplies the light that went through the strand (an extra absorption); baseColor is Cycles' Tint
#   diffuse, diffuseColor: a Lambertian lobe mixed in (scaled by 0.92)
#   absorption: added to the melanin's; kma_melanin's `absorp` output feeds it (its melanin is about 12.5 times Cycles' pigment amount)
# melaninRandomize and roughnessRandomize come from a per-strand hash: only the mean can be compared.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9hair import compare, region, variant
from m9props import over_prims

KARMA = {
    "melanin 0.5": ({}, (0.130, 0.103, 0.084)),
    "thickness 3": (dict(thicknessScale=3.0), (0.087, 0.080, 0.078)),
    "base 0.3": (dict(base=0.3), (0.124, 0.101, 0.084)),
    "base 0": (dict(base=0.0), (0.078, 0.078, 0.078)),
    "tint blue": (dict(tint=(0.2, 0.2, 1.0)), (0.077, 0.074, 0.084)),
    "tint 0.5": (dict(tint=(0.5, 0.5, 0.5)), (0.091, 0.083, 0.076)),
    "baseColor 0.5": (dict(baseColor=(0.5, 0.5, 0.5)), (0.127, 0.102, 0.084)),
    "baseColor 0.2": (dict(baseColor=(0.2, 0.2, 0.2)), (0.120, 0.099, 0.084)),
    "diffuse": (dict(diffuse=0.5, diffuseColor=(0.2, 0.6, 0.2)), (0.129, 0.194, 0.110)),
    "melaninRandomize": (dict(melaninRandomize=0.5), (0.133, 0.107, 0.087)),
    "roughnessRandomize": (dict(roughnessRandomize=0.5), (0.132, 0.104, 0.085)),
    "azimuthal 0.7": (dict(roughnessAnisotropic=1, roughnessAzimuthal=0.7), (0.137, 0.107, 0.085)),
    "ior 2": (dict(ior=2.0), (0.138, 0.111, 0.093)),
    "absorption": (dict(absorption=(0.4, 0.7, 1.4)), (0.095, 0.083, 0.079)),
}

# kma_melanin into kma_hair's absorption (the hair's own melanin 0): (mode, melanin, redness, scale) -> Karma 22
MELANIN = {
    "melanin 0.1": ((0, 0.1, 0.2, 1.0), (0.101, 0.086, 0.079)),
    "melanin 0.05": ((0, 0.05, 0.2, 1.0), (0.135, 0.106, 0.085)),
    "redness 1": ((0, 0.05, 1.0, 1.0), (0.143, 0.102, 0.081)),
    "redness 0": ((0, 0.05, 0.0, 1.0), (0.135, 0.107, 0.086)),
    "scale 3": ((0, 0.05, 0.2, 3.0), (0.089, 0.081, 0.079)),
    "mode 1": ((1, 0.05, 0.0, 1.0), (0.135, 0.107, 0.086)),
    "melanin 0.02": ((0, 0.02, 0.2, 1.0), (0.203, 0.162, 0.114)),
}


def melanin_prims(mode, melanin, redness, scale):
    shader = f'''        def Shader "m"
        {{
            uniform token info:id = "kma_melanin"
            int inputs:mode = {mode}
            float inputs:melanin = {melanin}
            float inputs:redness = {redness}
            float inputs:scale = {scale}
            color3f outputs:absorp
            color3f outputs:color
        }}'''
    hair = '''        over "h"
        {
            float inputs:melanin = 0
            color3f inputs:absorption.connect = </World/M/h/m.outputs:absorp>
        }
'''
    return over_prims(("M/h", "", hair + shader))


layers, _ = read_layers(sys.argv[1])
rows = {"melanin 0.5": (region(layers), KARMA["melanin 0.5"][1])}
for name, (inputs, karma) in KARMA.items():
    if name != "melanin 0.5":
        rows[name] = (variant(HERE, "i_" + name.replace(" ", "_"), **inputs), karma)
bad = compare(rows)
mel = {}
for name, (args, karma) in MELANIN.items():
    mel[name] = (variant(HERE, "m_" + name.replace(" ", "_"), prims=melanin_prims(*args)), karma)
bad += compare(mel, rtol=0.15, atol=0.02)
assert not bad, "\n".join(bad)
print("M09_hair_inputs OK")
