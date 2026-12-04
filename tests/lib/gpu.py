"""Helper for check.py scripts about GPU rendering (hython).

GPU scenes must pass on a machine without a GPU too: `available()` says whether this machine can render on one, and
`skip_without_gpu()` ends the check successfully when it cannot. CYCLES_TEST_GPU=0 turns the GPU scenes off, =1 makes a
missing GPU an error instead of a skip.
"""
import glob
import os
import shutil
import subprocess
import sys

import OpenImageIO as oiio


def _kernels_installed():
    for root in os.environ.get("HOUDINI_PATH", "").split(";"):
        if glob.glob(os.path.join(root, "dso/usd_plugins/hdHouCycles/cycles/lib/kernel_*.zst")):
            return True
    return False


def has_optix():
    """OptiX is an opt-in build (CYCLES_OPTIX=on)."""
    for root in os.environ.get("HOUDINI_PATH", "").split(";"):
        if glob.glob(os.path.join(root, "dso/usd_plugins/hdHouCycles/cycles/lib/kernel_optix*.zst")):
            return True
    return False


def backends():
    return ["cuda", "optix"] if has_optix() else ["cuda"]


def gpu_names():
    """Names of the NVIDIA GPUs as nvidia-smi lists them, empty without a driver."""
    if not shutil.which("nvidia-smi"):
        return []
    proc = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()] if proc.returncode == 0 else []


def available():
    want = os.environ.get("CYCLES_TEST_GPU", "")
    if want == "0":
        return False
    if os.environ.get("CUDA_VISIBLE_DEVICES") == "":
        return False
    found = bool(gpu_names()) and _kernels_installed()
    assert found or want != "1", "CYCLES_TEST_GPU=1 but there is no GPU (or no kernels are installed)"
    return found


def skip_without_gpu(name):
    if not available():
        print(f"{name} SKIPPED: no GPU")
        sys.exit(0)


def blocks(buf, size):
    """Mean of each `size` x `size` block: what is compared between devices, whose noise is different."""
    spec = buf.spec()
    roi_w, roi_h = spec.width // size, spec.height // size
    out = oiio.ImageBufAlgo.resize(buf, roi=oiio.ROI(0, max(roi_w, 1), 0, max(roi_h, 1), 0, 1, 0, spec.nchannels), filtername="box")
    return out.get_pixels(oiio.FLOAT)


def difference(a, b, size=8):
    """Largest block difference between two images, relative to the brightest block of the first one."""
    pa, pb = blocks(a, size), blocks(b, size)
    assert pa.shape == pb.shape, (pa.shape, pb.shape)
    return float(abs(pa - pb).max() / max(abs(pa).max(), 1e-3))
