# hython check: what the Karma Background Plate LOP authors (Houdini 22): the ground as a holdout (karma holdoutmode 2) with
# the LOP's material (karma_mtlx_ray_import nodes the delegate does not translate: the ground is not seen in the beauty, so the
# default surface does no harm), karma:global:use_background / background_iprfilter, and the holdout_shadow and holdout_diffuse
# render vars (husk names them holdout_shadows and holdout_diffuses). The plate image itself is composited by Karma's IPR
# filter, never by Cycles. Karma 22 (this scene, 128 spp):
#   C: lit ground and shadow 0 0 0 0, ball (0.95 0.12 0.12, alpha 1), chrome reflecting the ground 0.36
#   holdout_shadows: lit 0.01, next to the ball 0.33.   holdout_diffuses (holdouts;CD.+L): 0 in all four regions
# `holdouts;CD.+L` is the holdout's own diffuse light, from core patch 0011.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers
from m9props import box_mean

BOX = dict(lit=(0, 128, 72, 96), umbra=(56, 72, 40, 56), ball=(20, 40, 24, 40), chrome=(88, 104, 24, 32))
layers, _ = read_layers(sys.argv[1])
m = lambda name, box: box_mean(layers, name, BOX[box])
# The chrome box holds the sun's glint in one pixel (about 200: a 1 degree sun in a mirror; Karma 22 draws it at the same pixel, about 3,
# its samples being clamped to its colour limit), so the box is read with the beauty cut at 1.
assert {"C", "holdout_shadows", "holdout_diffuses"} <= set(layers), f"layers: {sorted(layers)}"
assert m("C", "lit").max() < 0.005 and m("C", "umbra").max() < 0.02, "the holdout ground is cut out of the image"
assert np.allclose(m("C", "ball"), (0.95, 0.12, 0.12, 1.0), atol=0.15), f"ball {m('C', 'ball')}"
chrome = box_mean({"C": np.minimum(layers["C"], 1)}, "C", BOX["chrome"])
assert abs(chrome[0] - 0.36) < 0.05, f"chrome reflection {chrome}"
assert m("holdout_shadows", "lit")[0] < 0.05 and 0.2 < m("holdout_shadows", "umbra")[0] < 0.7, "holdout_shadows"
# core patch 0011 fills holdouts;CD.+L: the holdout's own diffuse light, small on the lit ground (Karma .005) but not empty
assert 0 < m("holdout_diffuses", "lit")[0] < 0.1, f"holdout_diffuses {m('holdout_diffuses', 'lit')}"
print("M09_background_plate OK")
