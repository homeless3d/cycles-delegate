# hython check: KarmaSkyDomeLight, sun 60 degrees up at azimuth 135, turbidity 2, albedo 0.3, exposure -1, tint (1, 0.8, 0.6), no horizon blur, camera yawed 200 degrees.
# Karma 22 renders the sky seen directly (16 spp, deterministic): the table is its pixels (row, column) -> RGB.
# Houdini 21's Karma has no KarmaSkyDomeLight prim in its distributed plugins that differs from this; both
# use a Hosek-Wilkie sky, which Cycles' Sky Texture node has (type Hosek-Wilkie, no sun disc).
import sys
import OpenImageIO as oiio

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (32, 32), img.shape
KARMA = {
    (2, 2): (0.028, 0.040, 0.054),
    (2, 9): (0.029, 0.039, 0.052),
    (2, 16): (0.024, 0.034, 0.047),
    (2, 23): (0.020, 0.030, 0.043),
    (2, 29): (0.020, 0.030, 0.044),
    (6, 2): (0.033, 0.046, 0.060),
    (6, 9): (0.030, 0.042, 0.056),
    (6, 16): (0.027, 0.038, 0.052),
    (6, 23): (0.023, 0.034, 0.048),
    (6, 29): (0.026, 0.039, 0.052),
    (10, 2): (0.044, 0.059, 0.072),
    (10, 9): (0.039, 0.053, 0.067),
    (10, 16): (0.036, 0.051, 0.064),
    (10, 23): (0.034, 0.048, 0.061),
    (10, 29): (0.040, 0.055, 0.067),
    (13, 2): (0.065, 0.081, 0.088),
    (13, 9): (0.059, 0.075, 0.085),
    (13, 16): (0.057, 0.073, 0.083),
    (13, 23): (0.060, 0.075, 0.082),
    (13, 29): (0.054, 0.069, 0.077),
    (19, 2): (0.050, 0.100, 0.200),
    (19, 9): (0.050, 0.100, 0.200),
    (19, 16): (0.050, 0.100, 0.200),
    (19, 23): (0.050, 0.100, 0.200),
    (19, 29): (0.050, 0.100, 0.200),
    (28, 2): (0.050, 0.100, 0.200),
    (28, 9): (0.050, 0.100, 0.200),
    (28, 16): (0.050, 0.100, 0.200),
    (28, 23): (0.050, 0.100, 0.200),
    (28, 29): (0.050, 0.100, 0.200),
}
bad = []
for (r, c), want in KARMA.items():
    for k in range(3):
        got = float(img[r, c, k])
        if abs(got - want[k]) > 0.09 * want[k] + 0.004:
            bad.append(f"({r}, {c}) channel {k}: got {got:.3f}, Karma {want[k]:.3f}")
assert not bad, "; ".join(bad)
print("M03_physical_sky_rotated OK")
