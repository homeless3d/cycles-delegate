# hython check: light groups. Two groups of lights, "key" (a distant light) and "fill" (a dome of 0.5), and an
# emitter quad (lower right) tagged "glow" over a 0.5 grey floor; AOVs `C.*<L.'tag'>` split the beauty.
# Karma (measured on scene.usda, tags as `inputs:karma:light:lpetag`): on the floor C_key 0.106, C_fill 0.243, C 0.358.
# Karma only tags real mesh lights, so C_glow is only checked for Cycles, where it is the emission of the tagged
# object (1, 0.5, 0.25). scene_cycles_names.usda uses the Cycles names (`inputs:cycles:light:lightgroup`,
# `primvars:cycles:object:lightgroup`) and must give the same image.
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

def check(path, label):
    layers, _ = read_layers(path)
    def mean(name, box):
        x0, x1, y0, y1 = box
        return layers[name][y0:y1, x0:x1, :3].reshape(-1, 3).mean(axis=0)
    floor, glow = (4, 28, 4, 12), (20, 28, 20, 28)
    key, fill, beauty = mean("C_key", floor), mean("C_fill", floor), mean("C", floor)
    assert np.allclose(key, 0.106, atol=0.01), f"{label}: key {key}"
    assert np.allclose(fill, 0.243, atol=0.015), f"{label}: fill {fill}"
    # the emitter also lights the floor a little (bounce): that light belongs to the glow group
    total = key + fill + mean("C_glow", floor)
    assert np.allclose(beauty, total, atol=0.005), f"{label}: C {beauty} != key + fill + glow {total}"
    assert 0 < mean("C_glow", floor).max() < 0.03, f"{label}: the floor gets a little light from the glow group"
    assert np.allclose(mean("C_glow", glow), (1.0, 0.5, 0.25), atol=0.02), f"{label}: glow {mean('C_glow', glow)}"
    assert mean("C_key", glow).max() < 0.01 and mean("C_fill", glow).max() < 0.01, f"{label}: black quad"
    assert np.allclose(mean("C", glow), (1.0, 0.5, 0.25), atol=0.03), f"{label}: C on the emitter"

check(sys.argv[1], "karma names")
out = os.path.join(os.path.dirname(sys.argv[1]), "cycles_names.exr")
if os.path.exists(out):
    os.remove(out)
proc = subprocess.run(["husk", "--renderer", "HdHouCyclesPlugin", "-o", out, os.path.join(here, "scene_cycles_names.usda")],
                      capture_output=True, text=True)
assert proc.returncode == 0 and os.path.exists(out), proc.stderr
check(out, "cycles names")
print("M07_aov_lightgroups OK")
