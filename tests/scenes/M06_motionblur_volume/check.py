# hython check: velocity blur of volumes as Karma 22 does it (see scene.usda; HdHouCyclesField::sweptHandle). Each box is 0.9 wide
# with absorption 1 * density, its "vel" grid moves it 2 units over the shutter (48 units per second, one frame at 24 fps), so it
# sweeps x from -1.45 to 1.45. Karma keeps the swept volume as dense as the still one (the box's transmittance exp(-0.9) = 0.41 over
# the whole sweep): Karma moves a coarse lattice of cells over the volume and a
# lookup finds a cell that holds the point at some time of the shutter, not necessarily the ray's. The delegate keeps at each point
# the mean of the densities that pass it over the times they are there: the ramp's light side shows at the left end of the sweep, a
# mix towards its dense side over the rest. The sheared box moves each row at its own velocity (48 y / 0.45 per second). Every
# row's swept extent (transmittance under 0.7 of the backdrop's) and its transmittance over the sweep (Karma's single pixels that
# see the backdrop taken out) are compared with Karma 22's; with Match Karma Motion Blur off, Cycles' own lookup offset gives the
# mean over the shutter instead. Karma 22 does this with a render product; with husk's default product it gives the mean over the
# shutter as well (measured).
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
ROWS = {"box": range(14, 19), "ramp": range(34, 39), "shear": range(52, 61)}  # 8 px per unit, y = 2.5, 0, -2.5
INSIDE = math.exp(-0.9)


def profiles(img):
    red = img.get_pixels(oiio.FLOAT)[:, :, 0]
    return {name: [red[r, 40:88].tolist() for r in rows] for name, rows in ROWS.items()}


found = profiles(oiio.ImageBuf(sys.argv[1]))
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))


def median5(row):
    """Karma's profile with its outliers (single pixels that see the backdrop) taken out: a running median of 5 pixels."""
    padded = np.pad(np.asarray(row), 2, mode="edge")
    return np.array([np.median(padded[i:i + 5]) for i in range(len(row))])


for name in ROWS:
    # the shear's top and bottom rows cut the box's edge, which Karma keeps sharp and Cycles' trilinear filter does not
    rows = range(1, 7) if name == "shear" else range(len(ROWS[name]))  # rows 53 to 58
    worst, shift = 0.0, 0
    for r in rows:
        got, raw = np.array(found[name][r]), np.array(karma[name][r])
        g, w = got / got[0], median5(raw) / raw[0]
        inside_g, inside_w = np.nonzero(g < 0.7)[0], np.nonzero(raw / raw[0] < 0.7)[0]
        shift = max(shift, abs(int(inside_g[0]) - int(inside_w[0])), abs(int(inside_g[-1]) - int(inside_w[-1])))
        body = slice(max(inside_g[0], inside_w[0]) + 1, min(inside_g[-1], inside_w[-1]))
        worst = max(worst, float(np.abs(g[body] - w[body]).max()))
    print(f"{name}: swept extent within {shift} px of Karma 22's, transmittance over the sweep within {worst:.3f} (median of 5 px)")
    # The ramp: Karma's interior is 0.05 to 0.1 darker than the mean of the densities that pass (and lighter than the largest):
    # the cell a lookup finds is not the ray's time's. The shear: Karma's lattice carries the velocity of its cells, coarser
    # than the grid (the rows of zero velocity still sweep 0.3 units either side, those at the box's top and bottom less than
    # their velocity gives), so the extents differ by up to 3 px
    assert shift <= {"box": 1, "ramp": 2, "shear": 4}[name] and worst < {"box": 0.15, "ramp": 0.2, "shear": 0.25}[name], name
box = np.array(found["box"][2]) / found["box"][2][0]  # over the backdrop (the default light adds to it)
sweep = box[64 - 40 - 10:64 - 40 + 10]  # x from -1.25 to 1.25
print(f"box: transmittance over the sweep {sweep.min():.2f} to {sweep.max():.2f} (the still box {INSIDE:.2f})")
assert abs(sweep.mean() - INSIDE) < 0.03
ramp = np.array(found["ramp"][2]) / found["ramp"][2][0]
assert ramp[64 - 40 - 10] > ramp[64 - 40 + 10] + 0.15, "ramp: its left part must show at the left end of the sweep only"

# Cycles' own velocity blur: the lookup displaced by the velocity, the mean over the shutter (Match Karma Motion Blur off)
img, _, _ = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2, meta="metersPerUnit = 1")
pixels = img.get_pixels(oiio.FLOAT)
centre = pixels[16, 62:66, 0].mean() / pixels[16, 40, 0]
want = 1 - 0.45 * (1 - INSIDE)  # the middle of the sweep is covered for 0.9 of the 2 units
print(f"Cycles' own way: transmittance {centre:.2f} in the middle of the box's sweep (the mean over the shutter {want:.2f})")
assert abs(centre - want) < 0.05
print("M06_motionblur_volume OK")
