# hython check: UsdLux diffuse 0.5 and specular 0.25 scale the light on the diffuse plane (left) and in the metal's reflection
# (right) by those shares. Karma 22 on this scene: left 1.184 and right 1.430, 0.500 and 0.253 of its render with both multipliers
# at 1 (2.368 and 5.644). The delegate's render with both at 1 gave 2.312 and 6.530 (its rough metal reflected about 16 % more
# than Karma's), so the shares are checked against those: left 1.156, right 1.632, within 6 %. Before the fix both were unscaled.
# Since UsdPreviewSurface is single-scattering GGX the right is 1.586; the rest of the 16 % was the path-traced mode Karma was
# measured in.
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 64), a.shape
left = float(a[8:24, 8:24, :3].mean())
right = float(a[8:24, 40:56, :3].mean())
for name, got, want in (("diffuse plane", left, 0.5 * 2.312), ("metal plane", right, 0.25 * 6.530)):
    assert abs(got - want) <= 0.06 * want, f"{name}: got {got:.4f}, want {want:.4f}"
print("M03_light_multipliers OK")
