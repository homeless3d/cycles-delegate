# hython check: shaping:ies:angleScale 0.5 narrows the beam of M03_ies: UsdLux samples the profile at
# twice the angle. Karma's centre is 1.218 / 1.4187 of the unscaled light (28.4 here); the shape is
# checked against the candela table as in M03_ies, because Karma's samples of the profile come in steps.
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
    return candela(2 * theta) * math.cos(math.radians(theta)) ** 3
centre = img.getpixel(16, 16)[0]
assert abs(centre - 24.4) <= 0.12 * 24.4, f"centre: got {centre}, Karma 24.4"
for x in (17, 18, 19):
    got, want = img.getpixel(x, 16)[0], centre * falloff(x) / falloff(16)
    assert abs(got - want) <= 0.2 * want + 0.2, f"pixel {x}: got {got}, profile {want}"
assert img.getpixel(21, 16)[0] < 0.02 * centre, f"outside the narrowed beam: {img.getpixel(21, 16)[0]}"
print("M03_ies_angle_scale OK")
