# hython check: cycles:gpu_memory_limit. With almost no device memory allowed the scene data goes to host memory: slower, same
# image. Device memory is what the driver reports, so this is also checked against the render without limit.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import gpu
import variant

gpu.skip_without_gpu("M08_gpu_memory")
scene = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "M03_rect_texture"))
base = 'string cycles:device = "cuda"\nstring cycles:gpus = "first"\n'
free, m1, _ = variant.render(scene, base, "gpu_nolimit")
capped, m2, out = variant.render(scene, base + "int cycles:gpu_memory_limit = 1", "gpu_limit")
diff = gpu.difference(free, capped)
assert diff < 0.1, diff
print("M08_gpu_memory: differs by", diff, "peak", m1["peakMemory"], m2["peakMemory"])
print("M08_gpu_memory OK")
