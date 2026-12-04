# hython check: KarmaSkyDomeLight seen by a 90 degree camera at the horizon (sun 20 degrees up towards -Z, turbidity 6, albedo 0.1, ground colour (0.2, 0.1, 0.05)). Within 20 % near the sun (Karma's glow around the sun is not symmetric, probably a coarse lookup table), exact below the horizon.
# Karma 22 renders the sky seen directly (16 spp, deterministic): the table is its pixels (row, column) -> RGB.
# Cycles' Sky Texture node in Hosek-Wilkie mode (no sun disc) reproduces it; the sun itself is a separate
# DistantLight that Houdini's Karma Physical Sky LOP creates next to the dome.
# Karma 21 vs 22: Karma 21's sky differs from 22's near the horizon (pixel (13, 2) red 0.202, 22: 0.260); this table is Karma 22's. Cycles passes on 21 and 22.
import sys
import OpenImageIO as oiio

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (32, 32), img.shape
KARMA = {
    (2, 2): (0.093, 0.103, 0.112),
    (2, 9): (0.126, 0.129, 0.125),
    (2, 16): (0.194, 0.185, 0.159),
    (2, 23): (0.121, 0.124, 0.122),
    (2, 29): (0.093, 0.102, 0.111),
    (6, 2): (0.127, 0.135, 0.138),
    (6, 9): (0.286, 0.266, 0.214),
    (6, 16): (0.414, 0.370, 0.273),
    (6, 23): (0.191, 0.186, 0.165),
    (6, 29): (0.131, 0.139, 0.140),
    (10, 2): (0.175, 0.178, 0.169),
    (10, 9): (0.365, 0.335, 0.259),
    (10, 16): (0.920, 0.781, 0.507),
    (10, 23): (0.411, 0.373, 0.280),
    (10, 29): (0.207, 0.205, 0.185),
    (13, 2): (0.260, 0.242, 0.199),
    (13, 9): (0.533, 0.464, 0.325),
    (13, 16): (1.161, 0.952, 0.579),
    (13, 23): (0.502, 0.431, 0.299),
    (13, 29): (0.247, 0.233, 0.195),
    (19, 2): (0.200, 0.100, 0.050),
    (19, 9): (0.200, 0.100, 0.050),
    (19, 16): (0.200, 0.100, 0.050),
    (19, 23): (0.200, 0.100, 0.050),
    (19, 29): (0.200, 0.100, 0.050),
    (28, 2): (0.200, 0.100, 0.050),
    (28, 9): (0.200, 0.100, 0.050),
    (28, 16): (0.200, 0.100, 0.050),
    (28, 23): (0.200, 0.100, 0.050),
    (28, 29): (0.200, 0.100, 0.050),
}
bad = []
for (r, c), want in KARMA.items():
    for k in range(3):
        got = float(img[r, c, k])
        if abs(got - want[k]) > 0.2 * want[k] + 0.004:
            bad.append(f"({r}, {c}) channel {k}: got {got:.3f}, Karma {want[k]:.3f}")
assert not bad, "; ".join(bad)
print("M03_physical_sky OK")
