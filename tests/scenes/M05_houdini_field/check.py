# hython check: a HoudiniFieldAsset (.bgeo.sc) field, read with the HDK helper (hdHouCyclesGeo.so). density.bgeo.sc is a
# 10 x 10 x 10 volume of voxel size 0.1 centred on the origin with density 1 in every voxel; the volume shader is an
# absorption of 3 * density. Orthographic camera, 4 pixels per unit, emissive backdrop 1.0.
# A ray through the middle crosses the box [-0.5, 0.5] with trilinear edges (density 1 at the voxel centres +-0.45, 0 at
# +-0.55), i.e. 1.0 units of density 1: transmittance exp(-3) = 0.0498 (analytic). Karma 21 and 22 read the same file but measure 0 and 0.0075 in the
# middle: past optical depth about 1.5 their transmittance is not analytic, whatever the file (0.28 / 0.02 / 0 at absorption 1.5 / 2 / 3, analytic
# 0.223 / 0.135 / 0.050), and volumesteprate 1 or 4 does not change it. The comparison page of 2026-11-08 shows no volume in Cycles because it predates .bgeo support.
# The edge pixels are symmetric about the centre: the half-voxel shift of Cycles' VDB texture mapping is compensated in the
# delegate (field.cpp, shiftHalfVoxel).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
px = lambda x, y: img.getpixel(x, y)[0]
for x, y in ((4, 4), (28, 28), (4, 28), (10, 16), (22, 16), (16, 10), (16, 22)):
    assert abs(px(x, y) - 1.0) < 0.01, f"pixel ({x}, {y}) must show the backdrop"
want = math.exp(-3.0)
for x, y in ((15, 16), (16, 16), (17, 16), (16, 15), (16, 17)):
    assert abs(px(x, y) - want) < 0.015, f"pixel ({x}, {y}): {px(x, y):.3f}, analytic {want:.3f}"
# symmetry of the edges: pixel 14 / 17 and 13 / 18 around the pixel boundary 16 (within the noise of the volume sampling)
for a, b in ((14, 17), (13, 18)):
    assert abs(px(a, 16) - px(b, 16)) < 0.1, (a, b, px(a, 16), px(b, 16))
    assert abs(px(16, a) - px(16, b)) < 0.1, (a, b, px(16, a), px(16, b))
print("M05_houdini_field OK")
