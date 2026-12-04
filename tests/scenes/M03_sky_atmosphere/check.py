# hython check: Karma's Sky Atmosphere (Karma Physical Sky LOP, Atmospheric mode, defaults; sun 20 degrees up towards +X) seen from 100 m above sea level, with a grey floor and wall lit by the sun through it.
# Values measured with Karma 22 (husk, 1024 samples with `karma:global:pixeloracle` "uniform", 64 x 64): means over regions
# of the image, Karma's black pixels left out (14 % of them are black at any sample count, see docs/lessons.md). Rows and
# columns are (start, stop). Cycles' differences when this was written, CPU, CUDA and OptiX alike: sky 3 to 8 % darker,
# 12 to 13 % darker on the side of the sun, floor 3 to 5 % and wall 3 to 10 % brighter (5 % blue), 11 to 13 % darker just
# below the horizon. Without the atmosphere the floor and wall agree within 1 %.
# Regions avoid the edges of the wall and floor: Karma draws them about two pixels further from the centre than the camera
# puts them (Cycles is where the camera says), with or without the atmosphere.
# Karma 21 vs 22: Karma 21 is within 5 % of Karma 22 in every region (its sky 2 to 5 % darker near the sun); this table is
# Karma 22's and Cycles passes on Houdini 21 and 22.
import sys
import OpenImageIO as oiio

KARMA = {
    "sky top": ((0, 8, 36, 64), (0.00729, 0.01263, 0.02504), 0.11),
    "sky mid": ((12, 20, 36, 64), (0.01109, 0.01852, 0.03361), 0.11),
    "sky low": ((24, 30, 36, 64), (0.02604, 0.03847, 0.05431), 0.11),
    "sky left": ((4, 14, 0, 16), (0.00753, 0.01316, 0.02546), 0.11),
    "towards the sun": ((17, 26, 54, 64), (0.02036, 0.03288, 0.05458), 0.17),
    "floor": ((46, 56, 36, 60), (0.04840, 0.04283, 0.03900), 0.08),
    "wall": ((27, 34, 18, 25), (0.09817, 0.08272, 0.06603), 0.14),
    "below the horizon": ((34, 38, 40, 60), (0.00069, 0.00104, 0.00180), 0.18),
}

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (64, 64), img.shape
bad = []
for name, ((r0, r1, c0, c1), want, tolerance) in KARMA.items():
    got = img[r0:r1, c0:c1, :3].reshape(-1, 3).mean(axis=0)
    for k in range(3):
        if abs(got[k] - want[k]) > tolerance * want[k] + 0.0002:
            bad.append(f"{name} channel {k}: got {got[k]:.5f}, Karma {want[k]:.5f}")
assert not bad, "; ".join(bad)
print("M03_sky_atmosphere OK")
