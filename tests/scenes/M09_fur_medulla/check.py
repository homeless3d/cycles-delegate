# hython check: kma_fur's medulla (material.cpp, furMedulla) on the strand patch of M09_hair_shading, lit as there (front) and by a sun
# from behind the strands (back, towards the camera). The numbers are the mean colour of the strands above the floor in Karma 22
# (husk --convergence-mode pathtraced -p 64, the same scene with the inputs changed; kma_fur_2 renders the same). Cycles' Chiang has no
# medulla, so the fibre is a fit built from closures: the share of the fibre the medulla covers ((radius * ior)^1.3, times opacity) keeps
# only the cuticle's reflection and the medulla scatters the rest back (Diffuse) and on (Translucent), by tables of the phase, coloured by
# the pigment it crosses and damped where the fur is bright, fitted to 40 Karma renders (melanin 0.1 to 0.8, radius, phase, pigment,
# opacity, diffuse, ior, roughness, front and back light). Most rows are within 7 %; every row here within 18 % (or 0.015): the worst are a
# fully diffuse medulla lit from behind (green and blue, 0.013 over Karma: kma_hair itself is 0.008 over there) and a full-radius medulla
# (0.275 against 0.253). Radius 0 is kma_hair (Karma too). The pigment's weight was refitted (c (1.247 - 0.275 c)) when hair stopped
# lighting diffuse surfaces without caustics (M09_hair_caustics): the floor under the patch had lit the strands, bright fur most.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9hair import compare, region, shader_attrs, variant
from m9props import over_prims

SUN_BEHIND = ("sun", "", "        matrix4d xformOp:transform = ( (-0.4167,0.7501,0.5136,0),(0.8742,0.4856,0.0000,0),"
                         "(-0.2494,0.4490,-0.8580,0),(0,0,0,1) )")
# name -> (inputs, sun from behind, Karma 22 mean R G B)
KARMA = {
    "radius 0": (dict(medulla_radius=0.0), False, (0.154, 0.119, 0.091)),
    "radius 0.25": (dict(medulla_radius=0.25), False, (0.189, 0.148, 0.105)),
    "radius 1": (dict(medulla_radius=1.0), False, (0.253, 0.192, 0.123)),
    "back": ({}, True, (0.179, 0.139, 0.092)),
    "phase 0.5": (dict(medulla_phase=0.5), False, (0.171, 0.134, 0.097)),
    "phase 0.5 back": (dict(medulla_phase=0.5), True, (0.196, 0.145, 0.092)),
    "phase -0.5": (dict(medulla_phase=-0.5), False, (0.385, 0.282, 0.162)),
    "phase -0.5 back": (dict(medulla_phase=-0.5), True, (0.232, 0.170, 0.103)),
    "pigment 0": (dict(medulla_pigment=0.0), False, (0.268, 0.218, 0.151)),
    "opacity 0.5": (dict(medulla_opacity=0.5), False, (0.190, 0.149, 0.105)),
    "diffuse 1": (dict(medulla_diffuse=1.0), False, (0.172, 0.126, 0.090)),
    "diffuse 1 back": (dict(medulla_diffuse=1.0), True, (0.106, 0.084, 0.067)),
    "melanin 0.8": (dict(melanin=0.8), False, (0.125, 0.095, 0.080)),
    "melanin 0.1": (dict(melanin=0.1), False, (0.347, 0.319, 0.266)),
    "melanin 0.1 back": (dict(melanin=0.1), True, (0.264, 0.243, 0.202)),
    "melanin 0.2": (dict(melanin=0.2), False, (0.306, 0.262, 0.193)),
    "melanin 0.1 radius 0.25": (dict(melanin=0.1, medulla_radius=0.25), False, (0.286, 0.262, 0.216)),
    "ior 1.3": (dict(ior=1.3), False, (0.224, 0.173, 0.114)),
}

layers, _ = read_layers(sys.argv[1])
rows = {"default": (region(layers), (0.234, 0.182, 0.120))}
for name, (inputs, back, karma) in KARMA.items():
    tag = "f_" + name.replace(" ", "_").replace(".", "").replace("-", "m")
    if back:
        rows[name] = (variant(HERE, tag, prims=over_prims(SUN_BEHIND, ("M/h/h", "", shader_attrs(**inputs)))), karma)
    else:
        rows[name] = (variant(HERE, tag, **inputs), karma)
bad = compare(rows, rtol=0.18, atol=0.015)
assert not bad, "\n".join(bad)
print("M09_fur_medulla OK")
