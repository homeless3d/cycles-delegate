# hython check: the two renderer plugins of the library. HdHouCyclesPlugin (Cycles CPU) stays on the CPU, HdHouCyclesGPUPlugin
# (Cycles GPU) goes to the GPU and, when there is none, warns and renders on the CPU. Anything authored beats the plugin's
# default, under any of its names and also when it arrives after the delegate exists. Expected pixel from Karma (same scene as M03_dome): 0.4719 at
# (16, 16), 7 % tolerance.
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import gpu
import variant
from pxr import Gf, Usd, UsdGeom, UsdImagingGL

here = os.path.dirname(os.path.abspath(__file__))
GPU = "HdHouCyclesGPUPlugin"
root = os.path.join(here, "..", "..", "..")
variants = json.load(open(os.path.join(root, "src/houdini/settings.json")))["variants"]
gpu_samples = variants[GPU]["defaults"]["cycles:samples"]


def check(img, meta, what, device):
    got = img.getpixel(16, 16)[:3]
    assert all(abs(g - 0.4719) <= 0.07 * 0.4719 for g in got), f"{what}: pixel {got}"
    used = meta["device"].lower()
    on_gpu = any(n in used for n in ("cuda", "optix", "nvidia", "multi"))
    assert on_gpu == (device != "cpu"), f"{what}: rendered on {meta['device']}"


have_gpu = gpu.available()
if not have_gpu:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""  # also with CYCLES_TEST_GPU=0 on a machine that has one

# Cycles CPU: the image of run_test.sh, nothing to complain about, and a request for the GPU is still honoured
path = sys.argv[1]
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
check(oiio.ImageBuf(path), meta, "Cycles CPU", "cpu")
assert meta["totalSamples"] == 1024, meta["totalSamples"]  # Cycles' own default: Cycles CPU has none of its own
assert "not available" not in open(os.path.join(os.path.dirname(path), "husk.log")).read()
if have_gpu:
    img, m, out = variant.render(here, 'string cycles:device = "gpu"', "cpu_plugin_asks_gpu")
    check(img, m, "Cycles CPU, cycles:device gpu", "gpu")

# Cycles GPU: its default device, and its default samples are in the EXR header
img, m, out = variant.render(here, "", "gpu_plugin", renderer=GPU)
check(img, m, "Cycles GPU", "gpu" if have_gpu else "cpu")
assert ("not available" in out) != have_gpu, out[-400:]
assert m["totalSamples"] == gpu_samples, m["totalSamples"]

# What the scene authors wins, in every spelling, and the plugin says nothing about it
for tag, lines, samples in (("device", 'string cycles:device = "cpu"', gpu_samples),
                            ("device_plain", 'string device = "cpu"', gpu_samples),
                            ("samples", 'string cycles:device = "cpu"\nint cycles:samples = 3', 3),
                            ("samples_plain", 'string device = "cpu"\nint samples = 4', 4),
                            ("samples_karma", 'string device = "cpu"\nint karma:global:samplesperpixel = 5', 5)):
    img, m, out = variant.render(here, lines, "gpu_plugin_" + tag, renderer=GPU)
    check(img, m, tag, "cpu")
    assert "not available" not in out, (tag, out[-400:])
    assert m["totalSamples"] == samples, (tag, m["totalSamples"], samples)

# No GPU visible: Cycles GPU warns and renders on the CPU, the image is the same
os.environ["CUDA_VISIBLE_DEVICES"] = ""
img, m, out = variant.render(here, "", "gpu_plugin_no_gpu", renderer=GPU)
check(img, m, "Cycles GPU without a GPU", "cpu")
assert "not available" in out, out[-400:]

# The environment beats the plugin's default too
os.environ["CYCLES_DEVICE"] = "cpu"
img, m, out = variant.render(here, "", "gpu_plugin_env", renderer=GPU)
check(img, m, "Cycles GPU, CYCLES_DEVICE=cpu", "cpu")
assert "not available" not in out, out[-400:]
del os.environ["CYCLES_DEVICE"]

# Through Hydra (what Solaris does): both load by id, a setting that arrives after the delegate exists beats the default,
# under a lower-priority Karma name too. CUDA_VISIBLE_DEVICES is still empty: Cycles GPU is on the CPU here.
stage = Usd.Stage.Open(os.path.join(here, "scene.usda"))
params = UsdImagingGL.RenderParams()


def render_until_converged(engine):
    start = time.time()
    while time.time() - start < 60.0:
        try:
            engine.Render(stage.GetPseudoRoot(), params)  # its final GL composite raises in headless hython
        except Exception:
            pass
        if engine.IsConverged():
            return engine.GetRenderStats()
        time.sleep(0.005)
    raise AssertionError(f"not converged: {engine.GetRenderStats()}")


engine = UsdImagingGL.Engine()
assert engine.SetRendererPlugin(GPU), "no " + GPU
assert engine.GetRendererDisplayName(GPU) == "Cycles GPU", engine.GetRendererDisplayName(GPU)
assert engine.GetRendererDisplayName("HdHouCyclesPlugin") == "Cycles CPU", engine.GetRendererDisplayName("HdHouCyclesPlugin")
engine.SetRendererAov("color")
engine.SetRenderBufferSize(Gf.Vec2i(32, 32))
engine.SetCameraPath(UsdGeom.Camera.Get(stage, "/World/cam").GetPath())
engine.SetRenderViewport(Gf.Vec4d(0, 0, 32, 32))
engine.SetRendererSetting("cycles:adaptive_sampling", False)
assert engine.GetRendererSetting("cycles:samples") == gpu_samples, engine.GetRendererSetting("cycles:samples")
engine.SetRendererSetting("karma:global:samplesperpixel", 6)
stats = render_until_converged(engine)
assert stats["totalSamples"] == 6 and stats["numCompletedSamples"] == 6, stats
engine.SetRendererSetting("cycles:samples", 7)
stats = render_until_converged(engine)
assert stats["totalSamples"] == 7, stats  # and the Cycles name still beats the Karma one
print("M08_renderer_variants OK")
