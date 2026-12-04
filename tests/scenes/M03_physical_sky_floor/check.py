# hython check: an up-facing grey floor lit by the sky of a KarmaSkyDomeLight only (sun 20 degrees up, turbidity 3, black
# ground). Karma 22 image mean (256 spp): (0.0214, 0.0312, 0.0451); the sky is blue so the channels differ.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
got = a[..., :3].reshape(-1, 3).mean(axis=0)
want = (0.0214, 0.0312, 0.0451)
assert all(abs(g - w) <= 0.06 * w for g, w in zip(got, want)), f"mean {got}, Karma {want}"
print("M03_physical_sky_floor OK")
