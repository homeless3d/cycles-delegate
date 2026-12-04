# hython check: deformation and instance blur from caches with more samples inside the shutter than were read (16): 33 samples
# inside it. The stretcher's right edge moves at a constant speed from x = -0.5 to 2.5: the alpha of every pixel of its middle row is
# compared with the analytic coverage (tests/motion_common.py). The instance (a quad 1 wide) slides the same way on row 16. With the
# first samples alone both stopped part of the way and held still for the rest of the shutter.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import motion_common
import OpenImageIO as oiio

motion_common.check("M06_motionblur_dense_samples", sys.argv[0].replace("check.py", "scene.usda"), sys.argv[1])

img = oiio.ImageBuf(sys.argv[1])
steps = 4000
edges = [-0.5 + 3.0 * (i + 0.5) / steps for i in range(steps)]  # the instance's right edge over the shutter
worst = 0.0
for px in range(60, 150):
    x = (px + 0.5 - 96) / 16
    want = sum(1 for e in edges if e - 1 < x < e) / steps
    got = img.getpixel(px, 16)[3]
    worst = max(worst, abs(got - want))
    assert abs(got - want) <= 0.06, f"instance: coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
print(f"M06_motionblur_dense_samples OK (instance within {worst:.3f})")
