# hython check: a grey wall lit by a KarmaSkyDomeLight (sun 50 degrees up at azimuth 90, turbidity 3, albedo 0.5, ground colour
# (0.3, 0.2, 0.1)). Karma 22 image mean 256 spp: (0.0941, 0.0812, 0.0743); the sky and the ground colour each light the wall.
# Known difference: with a black ground Karma lights this vertical wall about 30 % less than Cycles (the sky near the horizon
# counts for less in Karma's lighting than in what its camera sees); up-facing surfaces agree (M03_physical_sky_floor).
# The ground colour term is exact in both (it is not scaled by intensity or exposure, in Karma neither).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
got = a[..., :3].reshape(-1, 3).mean(axis=0)
want = (0.0941, 0.0812, 0.0743)
assert all(abs(g - w) <= 0.06 * w for g, w in zip(got, want)), f"mean {got}, Karma {want}"
print("M03_physical_sky_light OK")
