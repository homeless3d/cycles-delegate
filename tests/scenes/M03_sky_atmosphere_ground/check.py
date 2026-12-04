# hython check: M03_sky_atmosphere with the ground seen by the camera (`groundvisibility` "*") and lowered 1000 m below sea
# level (`groundoffset`: vacuum between the ground and the air), and the atmosphere's `karma:object:lpetag` "sky" read
# as the world's light group (AOV C_sky, the second subimage).
# Values measured with Karma 22 as in M03_sky_atmosphere/check.py (64 x 64, 1024 samples, uniform oracle, Karma's black
# pixels left out). Cycles when this was written: sky 2 to 6 % darker, the ground under the camera and the floor 2 to 5 %
# brighter, the ground just below the horizon (far away, seen through the haze) 30 % darker. Karma lights the planet's
# ground with the distant light only, not with the sky (adding the sky's light made it 10 to 38 % too bright and blue).
# Karma 22 did not write the C_sky AOV ("Unsupported AOV settings"), so the light group is checked against Cycles' own
# colour: the sky and the planet's ground are all in it, the floor only by the sky's light.
import sys
import OpenImageIO as oiio

KARMA = {
    "sky top": ((0, 8, 36, 64), (0.00729, 0.01263, 0.02504), 0.10),
    "sky low": ((24, 30, 36, 64), (0.02600, 0.03845, 0.05430), 0.10),
    "ground": ((61, 64, 0, 64), (0.01756, 0.01442, 0.01087), 0.10),
    "floor": ((46, 56, 36, 60), (0.04840, 0.04283, 0.03900), 0.10),
    "just below the horizon": ((38, 41, 0, 4), (0.02577, 0.02204, 0.01797), 0.40),
}

image = oiio.ImageInput.open(sys.argv[1])
img = image.read_image(0, 0, 0, 3, oiio.FLOAT)
sky = image.read_image(1, 0, 0, 3, oiio.FLOAT)
assert image.spec().channelnames == ("C_sky.R", "C_sky.G", "C_sky.B"), image.spec().channelnames
assert img.shape[:2] == (64, 64), img.shape
mean = lambda a, r0, r1, c0, c1: a[r0:r1, c0:c1, :3].reshape(-1, 3).mean(axis=0)
bad = []
for name, ((r0, r1, c0, c1), want, tolerance) in KARMA.items():
    got = mean(img, r0, r1, c0, c1)
    for k in range(3):
        if abs(got[k] - want[k]) > tolerance * want[k] + 0.0002:
            bad.append(f"{name} channel {k}: got {got[k]:.5f}, Karma {want[k]:.5f}")
for name in ("sky top", "ground"):
    region = KARMA[name][0]
    color, group = mean(img, *region), mean(sky, *region)
    if abs(group - color).max() > 0.02 * color.max():
        bad.append(f"C_sky {name}: {group} is not the colour {color}")
color, group = mean(img, *KARMA["floor"][0]), mean(sky, *KARMA["floor"][0])
if not (0.02 * color[1] < group[1] < 0.5 * color[1] and group[2] > group[0]):
    bad.append(f"C_sky floor: {group} should be the bluish light of the sky, a share of {color}")
assert not bad, "; ".join(bad)
print("M03_sky_atmosphere_ground OK")
