# hython check: light groups of the closure passes (core patch 0009), Karma's `C<RD><L.'tag'>` and friends, against Karma: key is a distant light, fill a dome, glow
# an emitter quad, and a wall bounces the dome onto the floor. On Cycles the groups must also add up to the plain pass of the closure. Karma only tags real lights, so
# diffuse_glow is not compared with it. combined_fill has only one of the groups, so the film has to add the others to keep its block in order.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import karmaref
from exrlayers import read_layers

ref = karmaref.Reference(HERE, block=4, mean=0.03, largest=0.25)
layers, _ = read_layers(sys.argv[1])
for name in ("C", "diffuse", "diffuse_key", "diffuse_fill", "glossy", "glossy_key", "glossy_fill", "indirect", "indirect_key", "indirect_fill", "combined_fill"):
    ref.check(name, layers[name][..., :3])
if not ref.recording:
    glow = layers["diffuse_glow"][..., :3]
    total = layers["diffuse_key"][..., :3] + layers["diffuse_fill"][..., :3] + glow
    worst = abs(total - layers["diffuse"][..., :3]).max()
    print("diffuse: groups against the plain pass, largest pixel", worst)
    assert worst < 0.02, worst
    assert glow.max() > 0.001, "the emitter lights the floor"
    assert layers["indirect_fill"][..., :3].max() > 0.002, "the wall bounces the dome"
    assert layers["combined_fill"][..., :3].max() > layers["diffuse_fill"][..., :3].max() - 0.02
ref.finish()
print("M07_lightgroup_closures OK")
