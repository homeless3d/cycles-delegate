# hython check: a mesh light (LightAPI, intensity 0.5) bound to the 0.5 grey UsdPreviewSurface material under a dome light of 1. The
# light keeps its material: Karma 22 shows the material lit by the dome (0.47) plus the emission (0.5). Mean of rows and columns
# 10..21 (the mesh, filling the middle of the image) and of the top four rows (the plane behind, only lit by the dome), measured
# with Karma 22: 1.0133 and 0.4895.
# Karma 21 vs 22: 0.9925 and 0.5031 on 21; Cycles passes on both.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 32), a.shape
mesh = a[10:22, 10:22, :3].mean()
plane = a[0:4, :, :3].mean()
assert abs(mesh - 1.0133) <= 0.05 * 1.0133, f"mesh {mesh:.4f}, Karma 1.0133"
assert abs(plane - 0.4895) <= 0.05 * 0.4895, f"plane {plane:.4f}, Karma 0.4895"
print("M03_geometry_light_material OK")
