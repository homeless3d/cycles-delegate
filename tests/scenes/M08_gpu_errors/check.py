# hython check: a device that fails after it was chosen. Adaptive compilation is Cycles' own switch: it wants the kernel sources and nvcc, which the install
# does not have, so the CUDA kernels fail to load exactly as when they are missing or when the card is too new for them. husk starts again on the CPU and
# the image is right, or with CYCLES_DEVICE_FALLBACK=off ends with an error. Same pixel as M03_dome (Karma 0.4719, 7 %).
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import gpu

gpu.skip_without_gpu("M08_gpu_errors")
here = os.path.dirname(os.path.abspath(__file__))
exr = os.path.join(os.path.dirname(sys.argv[1]), "failed.exr")
env = dict(os.environ, CYCLES_DEVICE="cuda", CYCLES_GPUS="first", CYCLES_CUDA_ADAPTIVE_COMPILE="1")
command = ["husk", "--renderer", "HdHouCyclesPlugin", "-o", exr, os.path.join(here, "scene.usda")]

if os.path.exists(exr):
    os.remove(exr)
proc = subprocess.run(command, capture_output=True, text=True, env=env, timeout=240)
out = proc.stdout + proc.stderr
assert "hdHouCycles: error: rendering on" in out, out[-800:]
assert "starting the render again on the CPU" in out, out[-800:]
assert proc.returncode == 0, (proc.returncode, out[-800:])
meta = {a.name: a.value for a in oiio.ImageInput.open(exr).spec().extra_attribs}
assert "nvidia" not in meta["device"].lower(), meta["device"]
got = oiio.ImageBuf(exr).getpixel(16, 16)[:3]
assert all(abs(g - 0.4719) <= 0.07 * 0.4719 for g in got), got

if os.path.exists(exr):
    os.remove(exr)
proc = subprocess.run(command, capture_output=True, text=True, env=dict(env, CYCLES_DEVICE_FALLBACK="off"), timeout=240)
out = proc.stdout + proc.stderr
assert "hdHouCycles: error: rendering on" in out, out[-800:]
assert proc.returncode != 0, "the failure must reach whoever started husk"
print("M08_gpu_errors OK")
