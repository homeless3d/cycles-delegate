# hython check: IES beam (1000 cd in the axis, 0 beyond 45 degrees) on a 0.5 grey plane 4 units below
# a sphere light. Karma limits pixels to 20 (colorlimit), which hides this scene's real value: scaling
# the light down gives it, 28.4 at the centre. The shape is checked against the profile itself: the
# linear interpolation of the candela table times cos^3 of the angle, because Karma's own samples of
# the profile come in steps.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
TABLE = ((0, 1000), (10, 900), (20, 600), (30, 200), (45, 0))
def candela(theta):
    for (a, ca), (b, cb) in zip(TABLE, TABLE[1:]):
        if theta <= b:
            return ca + (cb - ca) * (theta - a) / (b - a)
    return 0.0
def falloff(x):
    theta = math.degrees(math.atan2(abs(x + 0.5 - 16) * 0.5, 4))
    return candela(theta) * math.cos(math.radians(theta)) ** 3
centre = img.getpixel(16, 16)[0]
assert abs(centre - 28.4) <= 0.08 * 28.4, f"centre: got {centre}, Karma 28.4"
for x in (17, 18, 19, 20):
    got, want = img.getpixel(x, 16)[0], centre * falloff(x) / falloff(16)
    assert abs(got - want) <= 0.15 * want + 0.05, f"pixel {x}: got {got}, profile {want}"
# the tail, where Cycles' smooth interpolation of the table parts from the straight lines
assert 0.5 * centre * falloff(22) / falloff(16) < img.getpixel(22, 16)[0] < 1.2 * centre * falloff(22) / falloff(16)
assert img.getpixel(28, 16)[0] < 0.002 * centre, f"outside the beam: {img.getpixel(28, 16)[0]}"
print("M03_ies OK")
