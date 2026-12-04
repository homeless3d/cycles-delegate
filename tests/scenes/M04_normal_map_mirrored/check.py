# hython check: tangents across a mirrored UV seam (x = 0). The normal map tilts towards +U, which is +X
# on the left quad (facing the light, 0.107 as in M04_normal_map) and -X on the right one, whose U
# runs backwards. Karma reverses the tangent where the UVs are mirrored (the bitangent stays along +v),
# so it shows 0.107 on both sides, and so do we. The seam itself must stay sharp.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
for x in (40, 64, 88, 93):
    got = img.getpixel(x, 32)[0]
    assert abs(got - 0.107) < 0.01, f"left quad, pixel {x}: {got}"
for x in (98, 104, 128, 152):
    got = img.getpixel(x, 32)[0]
    assert abs(got - 0.107) < 0.01, f"right quad, pixel {x}: {got}"
print("M04_normal_map_mirrored OK")
