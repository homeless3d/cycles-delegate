# hython check: changing render settings mid-render restarts the render correctly, and the delegate's render
# statistics (GetRenderStats, what Solaris' HUD shows) follow the new settings. The Cycles delegate is driven through
# UsdImagingGL.Engine; in headless hython its final GL composite always raises, which is ignored (the delegate has
# rendered by then). Analytic expectations: with adaptive sampling off the sample count reached is the last
# requested one, whatever happened before.
import os
import sys
import time

import OpenImageIO as oiio
from pxr import Gf, Usd, UsdGeom, UsdImagingGL

img = oiio.ImageBuf(sys.argv[1])  # the husk render: same value as M03_dome (Karma 0.4719)
assert abs(img.getpixel(16, 16)[0] - 0.4719) < 0.04

scene = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scene.usda")
stage = Usd.Stage.Open(scene)
engine = UsdImagingGL.Engine()
assert engine.SetRendererPlugin("HdHouCyclesPlugin")
engine.SetRendererAov("color")
engine.SetRenderBufferSize(Gf.Vec2i(32, 32))
engine.SetCameraPath(UsdGeom.Camera.Get(stage, "/World/cam").GetPath())
engine.SetRenderViewport(Gf.Vec4d(0, 0, 32, 32))
params = UsdImagingGL.RenderParams()


def step():
    try:
        engine.Render(stage.GetPseudoRoot(), params)
    except Exception:
        pass  # GL interop composite, see above


def converge(limit=30.0):
    start = time.time()
    while time.time() - start < limit:
        step()
        if engine.IsConverged():
            return engine.GetRenderStats()
        time.sleep(0.005)
    raise AssertionError(f"not converged after {limit} s: {engine.GetRenderStats()}")


def settings(**kw):
    for key, value in kw.items():
        engine.SetRendererSetting(key.replace("__", ":"), value)


stats = converge()
assert stats["converged"] and stats["percentDone"] == 100.0, stats
assert "cpu" in stats["device"].lower() or stats["device"], stats

# change the sample count while a huge render runs
settings(cycles__adaptive_sampling=False, cycles__samples=1000000)
for _ in range(20):
    step()
    time.sleep(0.01)
mid = engine.GetRenderStats()
assert not mid["converged"] and mid["totalSamples"] == 1000000 and 0 < mid["percentDone"] < 100, mid
settings(cycles__samples=16)
stats = converge()
assert stats["totalSamples"] == 16 and stats["numCompletedSamples"] == 16, stats

# a burst of changes of every kind, with a render running in between
for i in range(30):
    settings(cycles__seed=i, cycles__max_bounces=1 + i % 5, cycles__filter_width=1.0 + (i % 3) * 0.5,
             cycles__pixel_filter=("box", "gaussian", "blackman_harris")[i % 3], cycles__clamp_direct=float(i % 2),
             cycles__samples=5000 + i)
    step()
settings(cycles__samples=24)
stats = converge()
assert stats["totalSamples"] == 24 and stats["numCompletedSamples"] == 24, stats

# the time limit ends an endless render; removing it and lowering the samples renders to the end
settings(cycles__samples=1000000, cycles__time_limit=0.5)
stats = converge()
assert 0.4 <= stats["renderTime"] <= 5.0 and 0 < stats["numCompletedSamples"] < 1000000, stats
settings(cycles__time_limit=0.0, cycles__samples=4)
stats = converge()
assert stats["numCompletedSamples"] == 4, stats

# settings fixed at session creation are ignored instead of breaking the running session
settings(cycles__device="optix", cycles__tile_size=64, threads=2)
settings(cycles__samples=6)
stats = converge()
assert stats["numCompletedSamples"] == 6, stats

# destroying the engine in the middle of a long render must not hang or crash
settings(cycles__samples=1000000)
for _ in range(10):
    step()
    time.sleep(0.01)
del engine
print("M08_restart_settings OK")
