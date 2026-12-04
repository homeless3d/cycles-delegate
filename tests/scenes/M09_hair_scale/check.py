# hython check: 50 000 strands render. This scene is a hundred strands; the check writes the 50 000 strand stage (tools/make_m9_hair_scenes.py,
# strand_stage: six control points each, B-spline, widths 0.01, kma_hair) under tests/out, renders it with husk at 16 samples and prints
# husk's peak memory. The strands cover the floor patch (alpha over 0.9 in the middle). No assertion on an exact memory use: the one
# fixed bound is generous (a strand costs about 25 keys of 16 bytes plus the delegate's copies; the 100k strand render of the design
# study peaked at 1.24 GB with 8 keys per segment).
import os
import resource
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import OpenImageIO as oiio
from make_m9_hair_scenes import strand_stage

# the small scene first (what run_test.sh rendered)
img = oiio.ImageBuf(sys.argv[1])
assert img.getpixel(32, 20)[3] > 0.5, "the hundred strands are not in the image"

out = os.path.join(ROOT, "tests", "out", "M09_hair_scale")
os.makedirs(out, exist_ok=True)
scene = os.path.join(out, "strands50k.usda")
with open(scene, "w") as f:
    f.write(strand_stage(50000))
exr = os.path.join(out, "strands50k.exr")
if os.path.exists(exr):
    os.remove(exr)
before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
proc = subprocess.run(["husk", "--renderer", "HdHouCyclesPlugin", "-o", exr, scene], capture_output=True, text=True)
assert proc.returncode == 0 and os.path.exists(exr), f"husk failed:\n{proc.stdout}\n{proc.stderr}"
peak = max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before) / 1024.0
big = oiio.ImageBuf(exr)
alpha = big.getpixel(32, 20)[3]
print(f"50000 strands: alpha {alpha:.2f} in the middle, husk peak memory {peak:.0f} MB")
assert alpha > 0.9, f"the strands should cover the middle of the image: alpha {alpha:.2f}"
assert peak < 8000, f"husk peak memory {peak:.0f} MB"
print("M09_hair_scale OK")
