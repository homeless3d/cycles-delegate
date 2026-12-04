# hython check: primvars that change over the shutter on subdivision surfaces that move (core patch 0034; see scene.usda). As in
# M06_motionblur_primvar_moving, each surface slides from x = -2 to 2 over the shutter while its colour goes from 3/4 red to 3/4
# green, so the left end of its sweep is redder and the right end greener. Rows: diced by Cycles and moved by a transform
# (constant displayColor), diced by Cycles and moved by its points (vertex displayColor), refined on the CPU at level 2 and moved
# by its points (vertex displayColor), a pentagon diced by Cycles with a face-varying primvar the material reads. Each column's red
# share, red / (red + green), against Karma 22's (the surfaces shrink when subdivided, so there is no analytic profile here).
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np
import OpenImageIO as oiio

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
ROWS = {"diced_xform": 4.5, "diced_points": 1.5, "refined_points": -1.5, "ngon_primvar": -4.5}
COLUMNS = range(179, 221)  # x from -2.1 to 2.1 (10 px per unit, x = 0 at column 200)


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
for name in ROWS:
    got = np.array(found[name])
    k = np.convolve(np.pad(karma[name], 2, mode="edge"), np.ones(5) / 5, mode="valid")  # Karma's noise
    inner = slice(3, len(got) - 3)
    to_karma = float(np.abs(got - k)[inner].max())
    print(f"{name}: red share {got[1]:.2f} at the left end, {got[len(got) // 2]:.2f} in the middle, {got[-2]:.2f} at the right end; "
          f"largest difference from Karma 22 {to_karma:.3f}")
    assert to_karma < 0.06, name
    assert got[2] > 0.62 and got[-3] < 0.38, f"{name}: the colour does not follow the time of the ray"
print("M06_motionblur_primvar_subd OK")
