# hython check: M03_sky_atmosphere with a textured dome light seen by the camera (../M03_dome_hdri/halves.exr: red towards
# +X, blue towards -X, intensity 0.02) behind the atmosphere. The world shows the image itself through the atmosphere's
# transmittance; the light the atmosphere scatters and the ground receives from the dome is its mean.
# Values measured with Karma 22 as in M03_sky_atmosphere/check.py (64 x 64, 1024 samples, uniform oracle, Karma's black
# pixels left out). Below the horizon the ground is invisible to camera rays (`groundvisibility` "-primary") and Karma
# shows the dome beyond the planet, as Cycles does. Cycles when this was written: within 4 % everywhere checked.
import sys
import OpenImageIO as oiio

KARMA = {
    "sky top left": ((0, 8, 0, 8), (0.00703, 0.01140, 0.03675), 0.10),
    "sky top right": ((0, 8, 56, 64), (0.02638, 0.01428, 0.02986), 0.10),
    "dome below, blue half": ((61, 64, 0, 16), (0.00008, 0.00012, 0.02008), 0.10),
    "dome below, red half": ((61, 64, 48, 64), (0.02002, 0.00012, 0.00021), 0.10),
    "horizon right": ((33, 38, 56, 64), (0.02063, 0.00155, 0.00272), 0.10),
    "floor": ((46, 56, 36, 60), (0.05255, 0.04283, 0.04314), 0.10),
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
print("M03_sky_atmosphere_dome OK")
