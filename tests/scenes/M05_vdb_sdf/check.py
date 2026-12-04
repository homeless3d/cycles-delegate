# hython check: a signed distance field in a Volume prim is a surface (Karma's direct VDB iso
# surface). Sphere of radius 1 lit by a distant light from the camera side. Karma centre pixel on
# this scene: (0.1692, 0.0423, 0.0423) with alpha 1; Cycles must agree within 6%.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
c = img.getpixel(16, 16)
want = (0.1692, 0.0423, 0.0423)
assert c[3] == 1.0 and all(abs(g - w) <= 0.06 * w for g, w in zip(c[:3], want)), f"centre {c}, Karma {want}"
assert img.getpixel(16, 9)[3] == 1.0 and img.getpixel(16, 22)[3] == 1.0, "silhouette inside radius 1 must be covered"
assert img.getpixel(2, 2)[3] == 0.0 and img.getpixel(16, 5)[3] == 0.0, "pixels outside the sphere must be empty"
print("M05_vdb_sdf OK")
