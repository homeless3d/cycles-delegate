# hython check: without caustics the hair scatters no light onto the floor under it, as in Karma 22 (floor 0.1046 under the hair and
# under the black strands alike, colourless). The floor under the hair (left) is within 3 % of the floor under the black strands
# (right) and as grey; before the fix it was 1.26 times brighter and warm (0.148 0.128 0.114 against 0.104).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (64, 128), a.shape
left = a[4:60, 6:51, :3].reshape(-1, 3).mean(0)
right = a[4:60, 77:122, :3].reshape(-1, 3).mean(0)
assert 0.07 < right.mean() < 0.14, f"floor under the black strands: {right}"
assert abs(left.mean() / right.mean() - 1) <= 0.03, f"floor under the hair {left} against {right}"
assert max(left) - min(left) <= 0.03 * left.mean(), f"floor under the hair is tinted: {left}"
print("M09_hair_caustics OK")
