# hython check: the same wall with the sun 15 degrees up, turbidity 6 and ground albedo 0.1: the wall sees the bright, hazy horizon.
# Karma 22 image mean (256 spp): (0.0200, 0.0215, 0.0219).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
got = a[..., :3].reshape(-1, 3).mean(axis=0)
want = (0.0200, 0.0215, 0.0219)
assert all(abs(g - w) <= 0.06 * w for g, w in zip(got, want)), f"mean {got}, Karma {want}"
print("M03_physical_sky_wall_low OK")
