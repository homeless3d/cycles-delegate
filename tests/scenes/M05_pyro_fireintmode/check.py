# hython check: the pyro shader's Fire Scale Mode (fireintmode) on three fire-only spheres of radius 1 (temperature 2 at the
# centre to 0 at the surface, blackbody colour) in front of an emissive backdrop of 1, 8 px per unit, 1024 samples:
#   x=-4 (px 16): range mode (0)   x=0 (px 48): ramp mode (1, the default) with the default identity ramp
#   x=4 (px 80): ramp mode with the curved ramp (0, 0) (0.5, 0.1) (1, 1)
# Compared as the flux of the fire (sum of red minus the backdrop) over the disc, and over the shell 0.5 < r < 1 where the
# temperature is below 1 and the ramp acts. Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 1024 samples):
#   flux 139.9 / 154.5 / 135.4, shell 19.7 / 22.0 / 14.6
# Range and ramp modes are the same function with the default ramp, and Karma's 10 % between them is where the sphere is on
# screen, not the mode: swapping the two spheres keeps 139.9 on the left. (Single pixels of Karma's fire differ from their
# mirror images by up to a factor 2, which is where an earlier note of a faster falloff in ramp mode came from.)
# Cycles gave 154.3 / 154.7 / 144.9, shell 18.7 / 18.8 / 13.1: the fluxes within 15 %, the curved ramp's shell against the
# identity ramp's 0.70 (Karma 0.66).
import math
import sys
import OpenImageIO as oiio

KARMA_FLUX = [139.9, 154.5, 135.4]
KARMA_SHELL = [19.7, 22.0, 14.6]

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 32)
flux, shell = [], []
for cx in (16, 48, 80):
    total = outer = 0.0
    for y in range(32):
        for x in range(cx - 16, cx + 16):
            r = math.hypot(x + 0.5 - cx, y + 0.5 - 16) / 8
            red = img.getpixel(x, y)[0] - 1.0
            total += red
            if 0.5 <= r < 1.0:
                outer += red
    flux.append(total)
    shell.append(outer)
assert max(abs(c - 1.0) for c in img.getpixel(2, 2)[:3]) < 0.01, "backdrop"
for i, name in enumerate(("range", "ramp", "curve")):
    assert abs(flux[i] - KARMA_FLUX[i]) <= 0.15 * KARMA_FLUX[i], (name, flux, KARMA_FLUX)
# the same function in both modes with the default ramp
assert abs(flux[0] - flux[1]) <= 0.03 * flux[1], ("range vs ramp", flux)
# the curved ramp dims the cooler shell as in Karma, and leaves the core (temperature above 1) alone
ratio, karma_ratio = shell[2] / shell[1], KARMA_SHELL[2] / KARMA_SHELL[1]
assert abs(ratio - karma_ratio) <= 0.1, ("shell ratio", round(ratio, 3), round(karma_ratio, 3), shell)
assert flux[1] - shell[1] - (flux[2] - shell[2]) < 0.1 * flux[1], ("core", flux, shell)
print("M05_pyro_fireintmode OK")
