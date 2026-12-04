# hython check: primvars that change over the shutter on curves and points that move (core patch 0034; see scene.usda). As in
# M06_motionblur_primvar_moving, each prim slides from x = -2 to 2 over the shutter while its colour goes from 3/4 red to 3/4
# green, so the left end of its sweep is redder and the right end greener. Rows: round curves with a vertex displayColor, flat
# ribbons with a constant one, round curves with a float3 primvar the material reads, point spheres with a constant displayColor,
# point discs with a per-point primvar the material reads. Each column's red share, red / (red + green), against Karma 22's and,
# for the prims 1 wide on every row (the curves), against the analytic one.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np
import OpenImageIO as oiio

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
ROWS = {"tube_vertex": 4.5, "ribbon_constant": 2.25, "tube_primvar": 0.0, "spheres": -2.25, "discs": -4.5}
COLUMNS = range(177, 223)  # x from -2.3 to 2.3 (10 px per unit, x = 0 at column 200)


def expected(col):
    """Mean red share over the times the column's centre is covered by a prim 1 wide whose centre is at -2 + 4 t."""
    x = (col + 0.5 - 200) / 10
    t = np.linspace(0, 1, 4001)
    covered = np.abs(x - (-2 + 4 * t)) < 0.5
    return float(np.mean(0.75 - 0.5 * t[covered])) if covered.any() else None


pixels = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
found = {}
for name, y in ROWS.items():
    row = int(round(100 - 10 * y))
    band = pixels[row - 2:row + 3, :, :3].mean(axis=0)
    found[name] = [float(band[c, 0] / max(band[c, 0] + band[c, 1], 1e-6)) for c in COLUMNS]
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
want = np.array([expected(c) for c in COLUMNS])
for name in ROWS:
    got = np.array(found[name])
    k = np.convolve(np.pad(karma[name], 2, mode="edge"), np.ones(5) / 5, mode="valid")  # Karma's noise
    inner = slice(3, len(got) - 3)
    to_karma = float(np.abs(got - k)[inner].max())
    to_analytic = float(np.abs(got - want)[inner].max())
    print(f"{name}: red share {got[1]:.2f} at the left end, {got[len(got) // 2]:.2f} in the middle, {got[-2]:.2f} at the right end; "
          f"largest difference from Karma 22 {to_karma:.3f}, from the analytic {to_analytic:.3f}")
    assert to_karma < 0.06, name
    if name.startswith(("tube", "ribbon")):
        assert to_analytic < 0.05, name
    assert got[2] > 0.62 and got[-3] < 0.38, f"{name}: the colour does not follow the time of the ray"
print("M06_motionblur_primvar_curves OK")
