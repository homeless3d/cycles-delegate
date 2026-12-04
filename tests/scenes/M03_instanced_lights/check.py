# hython check: both instances of the sphere light light the plane. Under each light (pixels (24, 16) and (40, 16)) the plane
# gets that light as in M03_sphere (0.7662, measured with Karma) plus the other light 8 units away (about 9 % more); the
# point between them (32, 16) gets both. Karma 22: 0.826 and 0.845. Before the fix one light was rendered, at the prototype's own
# place in the middle (image mean 0.093 instead of 0.33): the instances' transforms were not applied.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 64), a.shape
for x in (24, 40):
    got = float(a[15:17, x - 1:x + 1, :3].mean())
    assert abs(got - 0.834) <= 0.1 * 0.834, f"under the light at column {x}: got {got:.4f}, want 0.834"
left, right = float(a[8:24, 8:28, :3].mean()), float(a[8:24, 36:56, :3].mean())
assert abs(left - right) <= 0.1 * max(left, right), f"the two instances differ: {left:.4f} and {right:.4f}"
print("M03_instanced_lights OK")
