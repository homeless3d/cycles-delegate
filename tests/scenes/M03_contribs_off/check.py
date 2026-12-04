# hython check: a sphere light whose Contributions (inputs:karma:light:contribs) is 'reflect' does not light a diffuse plane.
# Karma 22: black. Cycles name: inputs:cycles:light:use_diffuse = 0.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
assert a[..., :3].max() < 0.001, f"the plane is lit: max {a[..., :3].max():.4f}"
print("M03_contribs_off OK")
