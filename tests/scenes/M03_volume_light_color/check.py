# hython check: the fire volume of M03_volume_light with the light's inputs:intensity = 4 and inputs:color = (0.2, 0.5, 1). Karma 22
# (256 spp, ring means, ring i = i <= r < i + 1 pixels from the centre): what the camera sees does not change (red rings 2..5 =
# 1.260, 1.024, 0.824, 0.539); the light the volume casts is the emission times intensity times colour (x0.8, x2, x4 for the
# (2, 0.8, 0.2) flame): floor rings 9..14 red = 0.0193, 0.0169, 0.0154, 0.0131, 0.0119, 0.0107, green equal, blue half of them.
# Cycles scales the emission by that for every ray but the camera's (see M03_volume_light), and has no light sampling for
# volumes: the floor is noisier. Within 15 % of Karma's.
# Karma 21 renders volume lights about seven times brighter than 22 (see M03_volume_light); Cycles passes on both.
import sys
import numpy as np
import OpenImageIO as oiio

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (32, 32), img.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
ring = lambda i, c: img[..., c][(r >= i) & (r < i + 1)].mean()
for i, want in zip(range(2, 6), (1.260, 1.024, 0.824, 0.539)):
    assert abs(ring(i, 0) - want) <= 0.1 * want, f"volume ring {i}: got {ring(i, 0):.3f}, Karma {want:.3f}"
for i, want in zip(range(9, 15), (0.0193, 0.0169, 0.0154, 0.0131, 0.0119, 0.0107)):
    assert abs(ring(i, 0) - want) <= 0.15 * want, f"red ring {i}: got {ring(i, 0):.4f}, Karma {want:.4f}"
    assert abs(ring(i, 1) / ring(i, 0) - 1.0) < 0.05 and abs(ring(i, 2) / ring(i, 0) - 0.5) < 0.05, f"ring {i} colour"
print("M03_volume_light_color OK")
