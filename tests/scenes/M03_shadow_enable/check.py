# hython check: inputs:shadow:enable off. The light at x = -6 would throw the shadow of the blocker on
# x 1..3; Karma on this scene (and with shadows on, 0.0 there) gives 0.0141 in that zone, so the zone
# is lit like the plane around it.
import sys
import numpy as np
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
for name, zone, want in (("shadow zone", a[14:18, 18:22], 0.0141), ("beyond", a[14:18, 26:29], 0.0052),
                         ("above", a[24:28, 18:22], 0.0097)):
    assert abs(zone.mean() - want) <= 0.1 * want, f"{name}: got {zone.mean():.4f}, Karma {want}"
print("M03_shadow_enable OK")
