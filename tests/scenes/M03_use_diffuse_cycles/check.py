# hython check: a sphere light with the Cycles switch inputs:cycles:light:use_diffuse = 0 does not light a diffuse plane (analytic: black; the property is Cycles-only, Karma's equivalent is UsdLux inputs:diffuse = 0, M03_diffuse_off).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
assert a[..., :3].max() < 0.001, f"the plane is lit: max {a[..., :3].max():.4f}"
print("M03_use_diffuse_cycles OK")
