# hython check: by default the geometry of a cylinder light casts no shadow (same scene as M03_lightgeo_shadow). Karma 22: centre
# (rows and columns 14..17) 0.1231, left side (columns 2..5) 0.0663.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
centre, side = a[14:18, 14:18].mean(), a[14:18, 2:6].mean()
assert abs(centre - 0.1231) <= 0.06 * 0.1231, f"centre {centre:.4f}, Karma 0.1231"
assert abs(side - 0.0663) <= 0.08 * 0.0663, f"side {side:.4f}, Karma 0.0663"
print("M03_lightgeo_noshadow OK")
