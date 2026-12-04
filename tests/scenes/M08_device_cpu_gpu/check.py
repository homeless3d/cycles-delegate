# hython check: device selection. The scene asks for OptiX. In a build with OptiX on a machine with a GPU it must be used and give the image of the
# CPU; otherwise the delegate warns and renders on the CPU, which is also tested here on every machine by hiding the GPUs.
# Expected pixel from Karma (same scene as M03_dome): 0.4719 at (16, 16), 7 % tolerance.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import gpu
import variant

here = os.path.dirname(os.path.abspath(__file__))


def check(img, meta, what, device):
    got = img.getpixel(16, 16)[:3]
    assert all(abs(g - 0.4719) <= 0.07 * 0.4719 for g in got), f"{what}: pixel {got}"
    used = meta["device"].lower()
    on_gpu = any(n in used for n in ("cuda", "optix", "nvidia", "multi"))
    assert on_gpu == (device != "cpu"), f"{what}: rendered on {meta['device']}"


have_gpu = gpu.available()
have_optix = have_gpu and gpu.has_optix()
path = sys.argv[1]
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
check(oiio.ImageBuf(path), meta, "scene", "gpu" if have_optix else "cpu")
log = open(os.path.join(os.path.dirname(path), "husk.log")).read()
assert ("not available" in log) != have_optix, "OptiX without a GPU or in a build without it must warn, with both it must not"

# "gpu" takes what there is
if have_gpu:
    img, m, out = variant.render(here, 'string cycles:device = "gpu"', "any_gpu")
    check(img, m, "gpu", "gpu")
    assert "not available" not in out, out[-400:]

# No GPU visible: every request ends on the CPU; only an explicit one says so
os.environ["CUDA_VISIBLE_DEVICES"] = ""
for tag, lines, warning in (("cpu", 'string cycles:device = "cpu"', None),
                            ("auto", 'string cycles:device = "auto"', None),
                            ("gpu", 'string cycles:device = "gpu"', "not available"),
                            ("cuda", 'string cycles:device = "CUDA"', "not available"),
                            ("bogus", 'string cycles:device = "toaster"', "Unknown Cycles device"),
                            ("plain", 'string device = "optix"', "not available")):
    img, m, out = variant.render(here, lines, tag)
    check(img, m, tag, "cpu")
    if warning:
        assert warning in out, (tag, out[-400:])
    else:
        assert "not available" not in out and "Unknown" not in out, out[-400:]
del os.environ["CUDA_VISIBLE_DEVICES"]

# The environment beats the scene, in both directions
os.environ["CYCLES_DEVICE"] = "cpu"
img, m, out = variant.render(here, "", "env_cpu")
check(img, m, "CYCLES_DEVICE=cpu", "cpu")
assert "not available" not in out, out[-400:]
del os.environ["CYCLES_DEVICE"]
print("M08_device_cpu_gpu OK")
