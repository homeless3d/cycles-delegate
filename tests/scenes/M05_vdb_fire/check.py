# hython check: sphere VDB (radius 1) with density, flame and temperature grids. The volume material
# absorbs 0.5 * density and emits (2.0, 0.8, 0.2) * flame. Values measured with Karma on this scene
# (BRAY_HdKarma): centre (1.41, 0.57, 0.14), mid (0.28 * ...); Cycles must agree within 15%.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
centre = img.getpixel(16, 16)
mid = img.getpixel(12, 16)
corner = img.getpixel(3, 3)
for name, got, want in (("centre", centre, (1.4137, 0.5655, 0.1414)), ("mid", mid, (1.0051, 0.402, 0.1005))):
    assert all(abs(g - w) <= 0.15 * w for g, w in zip(got, want)), f"{name}: got {got[:3]}, Karma {want}"
assert max(corner[:3]) < 1e-3, f"corner outside the volume: {corner}"
# orange: the emission colour ratio survives the (grey) absorption
assert abs(centre[1] / centre[0] - 0.4) < 0.02 and abs(centre[2] / centre[0] - 0.1) < 0.01, centre
print("M05_vdb_fire OK")
