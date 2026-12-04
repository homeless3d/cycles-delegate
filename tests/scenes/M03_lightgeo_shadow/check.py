# hython check: Karma's "Light Geometry Casts Shadow" (inputs:karma:light:lightgeocastsshadow, Cycles name
# inputs:cycles:light:lightgeo_casts_shadow) on a cylinder light (radius 0.8, length 6, 3 units above the plane) under a sphere light
# 8 units up. The tube shades the plane under it. Karma 22: centre (rows and columns 14..17) 0.0001, left side (columns 2..5) 0.0383.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)[..., 0]
assert a.shape == (32, 32), a.shape
centre, side = a[14:18, 14:18].mean(), a[14:18, 2:6].mean()
assert centre < 0.005, f"under the tube: {centre:.4f}, Karma 0.0001"
assert abs(side - 0.0383) <= 0.15 * 0.0383, f"beside the tube: {side:.4f}, Karma 0.0383"
print("M03_lightgeo_shadow OK")
