# hython check: 100 000 instances. This scene is a hundred; the check writes the 100 000 instance stage (tools/make_m9_instance_scenes.py,
# instance_scale_stage: single-quad instances on a grid, one float `myval` each read by a material) under tests/out, renders it with husk at
# 16 samples and prints husk's peak memory. No assertion on an exact memory use: the one fixed bound is generous (the design study measured
# 790 MB without and 795 MB with one float per instance; a `ccl::Object` per instance is the larger part).
import os
import resource
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import OpenImageIO as oiio
from make_m9_instance_scenes import instance_scale_stage

img = oiio.ImageBuf(sys.argv[1])
assert img.getpixel(96 + 3, 64 + 2)[3] >= 0.0 and img.spec().width == 192

out = os.path.join(ROOT, "tests", "out", "M09_instance_scale")
os.makedirs(out, exist_ok=True)
scene = os.path.join(out, "instances100k.usda")
with open(scene, "w") as f:
    f.write(instance_scale_stage(100000))
exr = os.path.join(out, "instances100k.exr")
if os.path.exists(exr):
    os.remove(exr)
before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
proc = subprocess.run(["husk", "--renderer", "HdHouCyclesPlugin", "-o", exr, scene], capture_output=True, text=True)
assert proc.returncode == 0 and os.path.exists(exr), f"husk failed:\n{proc.stdout}\n{proc.stderr}"
peak = max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before) / 1024.0
big = oiio.ImageBuf(exr)
# the grid fills x -6 to 6, y -3.8 to 3.8 with 0.024 wide quads in 0.03 cells: a bit under 64 % of the area, with the values of `myval`
# (0 to 0.99, so some pixels are black but not empty)
alphas = [big.getpixel(x, y)[3] for x in range(20, 172, 5) for y in range(10, 118, 5)]
mean = sum(alphas) / len(alphas)
values = {round(big.getpixel(x, y)[0], 1) for x in range(20, 172) for y in (60, 61, 62, 63, 64)}
print(f"100000 instances: mean alpha {mean:.2f}, {len(values)} distinct values on a few rows, husk peak memory {peak:.0f} MB")
assert 0.4 < mean < 0.9, f"the grid should cover about 0.64 of the image: {mean:.2f}"
assert len(values) >= 5, "the per-instance myval values did not reach the shader"
assert peak < 12000, f"husk peak memory {peak:.0f} MB"
print("M09_instance_scale OK")
