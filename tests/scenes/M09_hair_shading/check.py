# hython check: kma_hair (Karma's hair shader) on 400 B-spline strands, mapped to Cycles' Principled Hair BSDF (Chiang model,
# melanin parametrization). 64 x 48 px; the numbers are the mean colour of the strands above the floor (x 19..44, y 12..22)
# in Karma 22 (husk --convergence-mode pathtraced -p 64, the same scene with the input changed). Cycles is within 10 percent
# (or 0.01) of every row without fitting beyond what the mapping does (material.cpp, hairNode); alpha over the strands is 0.80
# in both. Random colour and roughness come from a hash of the strand, so only the means are compared.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9hair import compare, region, variant

# input overrides -> Karma 22 mean R G B
KARMA = {
    "default": ({}, (0.155, 0.119, 0.091)),
    "brown": (dict(melanin=0.7, melaninRedness=0.2), (0.104, 0.087, 0.079)),
    "blond": (dict(melanin=0.2, melaninRedness=0.1), (0.217, 0.175, 0.125)),
    "red": (dict(melanin=0.5, melaninRedness=1.0), (0.155, 0.109, 0.083)),
    "dyed": (dict(melanin=0.1, baseColor=(0.1, 0.3, 0.8)), (0.167, 0.201, 0.177)),
    "rough 0.6": (dict(melanin=0.5, roughness=0.6), (0.150, 0.115, 0.090)),
    "smooth 0.15": (dict(melanin=0.5, roughness=0.15), (0.129, 0.104, 0.085)),
    "shift 0.2": (dict(melanin=0.5, shift=0.2), (0.145, 0.107, 0.084)),
    "coat 0.5": (dict(melanin=0.5, coat=0.5), (0.130, 0.104, 0.085)),
}

layers, _ = read_layers(sys.argv[1])
assert layers["C"].shape == (48, 64, 4)
base = region(layers)
alpha = base[3]
assert 0.75 < alpha < 0.85, f"coverage of the strands: {alpha:.3f}, Karma 22 0.80"

rows = {"default": (base, KARMA["default"][1])}
for name, (inputs, karma) in KARMA.items():
    if name != "default":
        rows[name] = (variant(HERE, "h_" + name.replace(" ", "_"), **inputs), karma)
bad = compare(rows)
assert not bad, "\n".join(bad)
print("M09_hair_shading OK")
