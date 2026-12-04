# hython check: deformation motion blur of curves. A vertical linear curve (width 0.5) whose two points slide sideways: x = -1, 0, 3 at
# frames 1, 2, 3 (point samples, no transform), the shutter open from frame 1.5 to 2.5, so x goes -0.5 -> 0 -> 1.5 (piecewise linear,
# break at the frame itself). Orthographic, 16 px per unit. The alpha of every pixel on the middle row is the fraction of the shutter
# during which the pixel centre is within 0.25 of the curve: analytic, as tests/motion_common.py does for meshes (M06). With
# disableMotionBlur the bar is sharp at x = 0.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import subprocess

TIMES, XS, HALF = (1, 2, 3), (-1.0, 0.0, 3.0), 0.25
OPEN, CLOSE = 1.5, 2.5


def x_at(t):
    for i in range(1, len(TIMES)):
        if t <= TIMES[i]:
            return XS[i - 1] + (XS[i] - XS[i - 1]) * (t - TIMES[i - 1]) / (TIMES[i] - TIMES[i - 1])
    return XS[-1]


steps = 4000
ends = [x_at(OPEN + (CLOSE - OPEN) * (i + 0.5) / steps) for i in range(steps)]
coverage = lambda x: sum(1 for e in ends if abs(e - x) < HALF) / steps

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)
worst = 0.0
for px in range(192):
    x = (px + 0.5 - 96) / 16
    got, want = img.getpixel(px, 48)[3], coverage(x)
    worst = max(worst, abs(got - want))
    assert abs(got - want) <= 0.04, f"coverage at x={x:.2f} is {got:.3f}, expected {want:.3f}"
for py in (30, 70):  # the whole length of the curve is blurred alike
    for px in (96, 104, 112):
        assert abs(img.getpixel(px, py)[3] - img.getpixel(px, 48)[3]) <= 0.06, f"coverage differs between rows at px {px}"
print(f"blurred over x from -0.75 to 1.75, largest deviation {worst:.3f}")

# the same stage with disableMotionBlur, rendered at frame 2 (a sublayer does not carry the stage's start time code)
out = os.path.join(os.path.dirname(os.path.dirname(HERE)), "out", "M09_curve_motionblur", "variants")
os.makedirs(out, exist_ok=True)
layer, exr = os.path.join(out, "sharp.usda"), os.path.join(out, "sharp.exr")
with open(layer, "w") as f:
    f.write(f'''#usda 1.0
(
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 2
    endTimeCode = 2
    subLayers = [@{os.path.join(HERE, "scene.usda")}@]
)
over "Render"
{{
    over "settings"
    {{
        bool disableMotionBlur = 1
    }}
}}
''')
if os.path.exists(exr):
    os.remove(exr)
proc = subprocess.run(["husk", "-f", "2", "--renderer", "HdHouCyclesPlugin", "-o", exr, layer], capture_output=True, text=True)
assert proc.returncode == 0 and os.path.exists(exr), f"husk failed:\n{proc.stdout}\n{proc.stderr}"
sharp = oiio.ImageBuf(exr)
alpha = lambda x: sharp.getpixel(int(96 + x * 16), 48)[3]
assert alpha(0.0) > 0.95 and alpha(0.2) > 0.95 and alpha(-1.0) == 0.0 and alpha(1.0) == 0.0, "the bar is not sharp without motion blur"

# The same blur on the GPU: CUDA cut it to the sweep of the centreline before core patch 0016 (the object bounds lacked the radius)
import curveblur
curveblur.check_gpu("M09_curve_motionblur", HERE, sys.argv[1], 2)
print("M09_curve_motionblur OK")
