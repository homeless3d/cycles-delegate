# hython check: the gel light filter's diffuse multiplier 0 switches the light off for the diffuse plane. Karma 22: black.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
assert a[..., :3].max() < 0.001, f"the plane is lit: max {a[..., :3].max():.4f}"
print("M03_light_filter_gel_off OK")
