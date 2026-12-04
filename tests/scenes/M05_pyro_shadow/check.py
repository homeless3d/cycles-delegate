# hython check: the pyro shader's shadow branch. Two smoke spheres (Karma pyro shader, density scale 3, shadow density 1 and
# 0.2) in front of a floor lit by a tilted distant light, so the shadows fall clear of the spheres (2.4 units to the right).
# The shader picks its shadow absorption with `ray:isshadowray` (kma_rayimport = a dot node with that note), which the delegate
# maps to Light Path's Is Shadow Ray. Shadow / floor measured with Karma 21: 0.119 (shadowint 1) and 0.638 (shadowint 0.2)
# (Karma 22: 0.115 and 0.636);
# the floor itself is brighter in Cycles (0.134 against 0.060: the distant light's calibration, not the volume).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 64)


def mean(cx, cy=32, h=3):
    values = [img.getpixel(x, y)[0] for x in range(cx - h, cx + h + 1) for y in range(cy - h, cy + h + 1)]
    return sum(values) / len(values)


floor = mean(10)
assert floor > 0.02, floor
dense, light = mean(51) / floor, mean(99) / floor
assert abs(dense - 0.119) < 0.05, ("dense shadow", dense)
assert abs(light - 0.638) < 0.08, ("light shadow", light)
assert light > 3 * dense, (dense, light)
print("M05_pyro_shadow OK")
