# hython check: UsdPreviewSurface is a single-scattering GGX lobe. The mean of each half against the analytic reflection of the
# rect light (numerical integration of GGX with height-correlated Smith masking and Schlick's Fresnel, F0 0.9): roughness 0.4
# 3.680, roughness 0.7 2.217, within 3 %. Cycles' multiple-scattering GGX, which the delegate used before, gave 3.79 and 3.05
# (1.03 and 1.38 of them). Karma 22 gives 0.91 and 0.97 of them (its UsdPreviewSurface reflects less than the formula at 0.4).
import sys
import OpenImageIO as oiio

a = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert a.shape[:2] == (32, 64), a.shape
left = float(a[:, :32, :3].mean())
right = float(a[:, 32:, :3].mean())
for name, got, want in (("roughness 0.4", left, 3.680), ("roughness 0.7", right, 2.217)):
    assert abs(got - want) <= 0.03 * want, f"{name}: got {got:.4f}, want {want:.4f}"
print("M04_preview_surface_rough_metal OK")
