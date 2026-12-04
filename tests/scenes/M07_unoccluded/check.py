# hython check: the LPE modifiers unoccluded; and shadow; (core patch 0005) against Karma 22: the light shadow rays lost, added back to the beauty and to the
# direct and indirect diffuse light, and as a ratio. The occluded image must stay as it is.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref
from exrlayers import read_layers

ref = karmaref.Reference(HERE, block=8, mean=0.02, largest=0.2)
layers, _ = read_layers(sys.argv[1])
for name in ("C", "unoccluded", "diffuse", "diffuse_unoccluded", "indirect", "indirect_unoccluded", "shadow_beauty", "shadow_diffuse"):
    ref.check(name, layers[name][..., :3])
if not ref.recording:
    assert (layers["unoccluded"][..., 0].mean() - layers["C"][..., 0].mean()) > 0.01, "something is occluded in this scene"
    assert (layers["unoccluded"][..., :3] - layers["C"][..., :3]).min() > -0.05, "adding light must not darken"
ref.finish()
print("M07_unoccluded OK")
