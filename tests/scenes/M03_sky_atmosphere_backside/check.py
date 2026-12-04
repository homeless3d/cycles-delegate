# hython check: M03_sky_atmosphere with `renderbackside` on: below the horizon camera rays go on through the planet (its
# ground stays invisible to them, `groundvisibility` "-primary") and see the atmosphere on its other side.
# Values measured with Karma 22 as in M03_sky_atmosphere/check.py (64 x 64, 1024 samples, uniform oracle, Karma's black
# pixels left out). The bottom rows look 40 to 45 degrees down: their rays come out of the planet on its day side towards
# the sun (right), at dusk in the middle and on its night side (left). Cycles when this was written: day side 7 to 8 %
# darker, dusk 18 to 24 % darker. Not checked: the night side, which Karma shows about as bright as the day side
# (0.0065, 0.0084, 0.012) while Cycles leaves it nearly black (the planet's shadow); Karma's reason is not known.
import sys
import OpenImageIO as oiio

KARMA = {
    "sky top": ((0, 8, 36, 64), (0.00729, 0.01263, 0.02504), 0.10),
    "other side, day": ((61, 64, 40, 64), (0.00653, 0.01183, 0.02408), 0.15),
    "other side, dusk": ((61, 64, 24, 40), (0.00289, 0.00396, 0.00701), 0.30),
}

img = oiio.ImageInput.open(sys.argv[1]).read_image(0, 0, 0, 3, oiio.FLOAT)
assert img.shape[:2] == (64, 64), img.shape
bad = []
for name, ((r0, r1, c0, c1), want, tolerance) in KARMA.items():
    got = img[r0:r1, c0:c1, :3].reshape(-1, 3).mean(axis=0)
    for k in range(3):
        if abs(got[k] - want[k]) > tolerance * want[k] + 0.0002:
            bad.append(f"{name} channel {k}: got {got[k]:.5f}, Karma {want[k]:.5f}")
assert not bad, "; ".join(bad)
print("M03_sky_atmosphere_backside OK")
