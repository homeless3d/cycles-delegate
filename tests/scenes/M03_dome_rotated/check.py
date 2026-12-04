# hython check: the dome of M03_dome_hdri turned 90 degrees around Y, so the blue half of the image
# now faces the camera (+Z) and the red half -Z. A diffuse sphere of albedo 0.5: a normal n sees
# (1 + n.z) / 2 of blue. Zones of 6x6 pixels, because Karma's single pixels are too noisy to compare. The values are
# Karma 22's (its render for the comparison gallery, 3x supersampled): Karma draws the Sphere prim as a Catmull-Clark
# limit, 0.921 of the radius across, so the side zones (17 px out of 21) are nearer its rim than on a true sphere.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (64, 64), a.shape
def zone(cx, cy):
    return [float(a[cy - 3:cy + 3, cx - 3:cx + 3, c].mean()) for c in (0, 2)]
for name, centre, want in (("centre", (32, 32), (0.004, 0.499)), ("right", (49, 32), (0.112, 0.362)), ("left", (15, 32), (0.131, 0.371)),
                           ("top", (32, 15), (0.138, 0.337)), ("bottom", (32, 49), (0.12, 0.375))):
    red, blue = zone(*centre)
    assert abs(red - want[0]) <= 0.05 and abs(blue - want[1]) <= 0.05, f"{name}: red {red:.3f}, blue {blue:.3f}, expected {want[0]:.3f}, {want[1]:.3f}"
assert a[2, 2, 3] == 0.0, "the dome must stay invisible to the camera"
print("M03_dome_rotated OK")
