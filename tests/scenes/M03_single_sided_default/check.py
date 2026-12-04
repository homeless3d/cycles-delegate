# hython check: a single sided rect light (the default) turned away from the plane does not light it. Karma 22: black.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
assert a[..., :3].max() < 0.001, f"the plane is lit: max {a[..., :3].max():.4f}"
print("M03_single_sided_default OK")
