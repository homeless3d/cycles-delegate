# hython check: M03_sky_atmosphere with the sun's `inputs:cycles:light:sky_model` = "Nishita": Cycles' Nishita sky in the place of Karma's model (Cycles only, Karma does not read the name).
# Compared with the Karma 22 measurements of M03_sky_atmosphere (same regions; Karma's black pixels left out there).
# Nishita is another model (single scattering, spectral, fixed scale heights and Mie anisotropy) with the same
# atmosphere amounts, scaled so its sun entering the atmosphere has the light's irradiance. Measured when this was written
# (Houdini 22, CPU): sky 17 to 36 % darker than Karma and less blue, the side of the sun 1.2 times brighter than the other
# (Karma 1.26), floor and wall lit through Nishita's air within 10 % of Karma. Below the horizon Nishita's own ground fade
# (Karma is black there): not checked.
import sys
import OpenImageIO as oiio

KARMA = {  # region (rows, columns), Karma 22 mean, allowed ratio Cycles Nishita / Karma
    "sky top": ((0, 8, 36, 64), (0.00729, 0.01263, 0.02504), (0.55, 1.0)),
    "sky mid": ((12, 20, 36, 64), (0.01109, 0.01852, 0.03361), (0.55, 1.0)),
    "sky low": ((24, 30, 36, 64), (0.02604, 0.03847, 0.05431), (0.55, 1.0)),
    "sky left": ((4, 14, 0, 16), (0.00753, 0.01316, 0.02546), (0.55, 1.0)),
    "towards the sun": ((17, 26, 54, 64), (0.02036, 0.03288, 0.05458), (0.55, 1.0)),
    "floor": ((46, 56, 36, 60), (0.04840, 0.04283, 0.03900), (0.85, 1.15)),
    "wall": ((27, 34, 18, 25), (0.09817, 0.08272, 0.06603), (0.85, 1.15)),
}

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (64, 64), img.shape
mean = lambda r0, r1, c0, c1: img[r0:r1, c0:c1, :3].reshape(-1, 3).mean(axis=0)
bad = []
for name, ((r0, r1, c0, c1), want, (lo, hi)) in KARMA.items():
    got = mean(r0, r1, c0, c1)
    for k in range(3):
        if not lo * want[k] <= got[k] <= hi * want[k]:
            bad.append(f"{name} channel {k}: got {got[k]:.5f}, Karma {want[k]:.5f} (ratio {got[k] / want[k]:.2f}, allowed {lo} to {hi})")
# The sun is on the right (+X): its side of the sky is brighter than the other, and the sky is blue
left, right = mean(17, 26, 0, 10), mean(17, 26, 54, 64)
if not (right > 1.1 * left).all():
    bad.append(f"the side of the sun {right} is not brighter than the other {left}")
top = mean(0, 8, 36, 64)
if not top[2] > 1.5 * top[0]:
    bad.append(f"the sky overhead is not blue: {top}")
assert not bad, "; ".join(bad)
print("M03_sky_atmosphere_nishita OK")
