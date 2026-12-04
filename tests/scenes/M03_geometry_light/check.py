# hython check: a mesh with UsdLuxLightAPI (what the Geometry Light LOP authors), 1 x 1, intensity 100, four
# units above a grey plane: radiance 100 like a rect light of the same size (and seen from both sides).
# Mean of each ring of pixels around the centre, ring i = pixels with i <= r < i + 1, measured with
# Karma 22 (256 spp). The rings 0..2 are the light itself and its pixel filter (Karma clamps pixels at
# 20 and filters, Cycles shows 100): not compared. Houdini 21's Karma measured the same.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
y, x = np.mgrid[0:32, 0:32]
r = np.hypot(x + .5 - 16, y + .5 - 16)
KARMA = {3: 0.6861, 4: 0.5459, 5: 0.4636, 6: 0.3599, 7: 0.2750, 8: 0.2161, 9: 0.1685, 10: 0.1395, 11: 0.1066, 12: 0.0839, 13: 0.0658}
for i, want in KARMA.items():
    got = a[(r >= i) & (r < i + 1)].mean()
    assert abs(got - want) <= 0.08 * want + 0.002, f"ring {i}: got {got:.4f}, Karma {want:.4f}"
# the light is the only thing in the scene: the grey world must have gone black far away
assert a[(r >= 15)].mean() < 0.06, "the world is still lit"
print("M03_geometry_light OK")
