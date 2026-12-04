# hython check: an unshadowed rect light with shadow:color 0.5 lights both planes as the same light without it does: the
# delegate's render of this scene without shadow:color gives 2.312 on the diffuse plane and 6.530 in the metal's reflection
# (M03_light_multipliers), within 6 %. (Karma 22 gives 2.368 and 5.644 without shadow:color: its rough metal reflects less.)
# Before the fix: 1.736 and 3.908, 0.75 and 0.60 of it.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 64), a.shape
left = float(a[8:24, 8:24, :3].mean())
right = float(a[8:24, 40:56, :3].mean())
for name, got, want in (("diffuse plane", left, 2.312), ("metal plane", right, 6.530)):
    assert abs(got - want) <= 0.06 * want, f"{name}: got {got:.4f}, want {want:.4f}"
print("M03_shadow_color_reflection OK")
