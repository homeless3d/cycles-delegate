# hython check: a vertical grey wall lit by the sky of a KarmaSkyDomeLight alone (sun 50 degrees up at azimuth 90, turbidity 3, albedo
# 0.5, black ground). Karma 22 image mean (256 spp): (0.0204, 0.0321, 0.0498). Vertical surfaces see the bright sky near the horizon
# most: an earlier version of the horizon fade lit them 30 % too much (M03_physical_sky_light hid it, with a ground colour).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
got = a[..., :3].reshape(-1, 3).mean(axis=0)
want = (0.0204, 0.0321, 0.0498)
assert all(abs(g - w) <= 0.06 * w for g, w in zip(got, want)), f"mean {got}, Karma {want}"
print("M03_physical_sky_wall OK")
