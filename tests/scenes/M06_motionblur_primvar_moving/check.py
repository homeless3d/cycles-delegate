# hython check: primvars that change over the shutter on prims that move (core patch 0034; see scene.usda). A quad 1 wide slides
# from x = -2 to 2 over the shutter while its colour goes from 3/4 red to 3/4 green (red at frame 1, green at frame 3, the shutter
# frames 1.5 to 2.5): a ray at the time t sees the colour of t, so the left end of the sweep is redder and the right end greener
# (the mean over the shutter, what the delegate gave before, makes the sweep one colour). Rows: constant displayColor moved by a
# transform, vertex displayColor moved by its points, a float3 primvar read by the material, and an animated `st` reading a ramp
# texture. Each column's red share, red / (red + green), against the analytic one (the mean of 3/4 - t/2 over the times the column
# is covered) and Karma 22's.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np
import OpenImageIO as oiio

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
ROWS = {"constant": 4.5, "vertex": 1.5, "primvar": -1.5, "uv": -4.5}
COLUMNS = range(176, 224)  # x from -2.4 to 2.4 (10 px per unit, x = 0 at column 200)


def expected(col):
    """Mean red share over the times the column's centre is covered: the quad's centre is at -2 + 4 t."""
    x = (col + 0.5 - 200) / 10
    t = np.linspace(0, 1, 4001)
    covered = np.abs(x - (-2 + 4 * t)) < 0.5
    return float(np.mean(0.75 - 0.5 * t[covered])) if covered.any() else None


pixels = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
found = {}
for name, y in ROWS.items():
    row = int(100 - 10 * y)
    band = pixels[row - 5:row + 5, :, :3].mean(axis=0)
    found[name] = [float(band[c, 0] / max(band[c, 0] + band[c, 1], 1e-6)) for c in COLUMNS]
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
want = [expected(c) for c in COLUMNS]
for name in ROWS:
    got = np.array(found[name])
    ana = np.array(want)
    k = np.convolve(karma[name], np.ones(5) / 5, mode="same")  # Karma's noise
    inner = slice(3, len(got) - 3)
    to_analytic = float(np.abs(got - ana)[inner].max())
    to_karma = float(np.abs(got - k)[inner].max())
    print(f"{name}: red share {got[0]:.2f} at the left end, {got[len(got) // 2]:.2f} in the middle, {got[-1]:.2f} at the right end; "
          f"largest difference from the analytic {to_analytic:.3f}, from Karma 22 {to_karma:.3f}")
    assert to_analytic < 0.04 and to_karma < 0.06, name
    assert got[2] > 0.65 and got[-3] < 0.35, f"{name}: the colour does not follow the time of the ray"
print("M06_motionblur_primvar_moving OK")
