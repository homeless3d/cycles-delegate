# hython check: UsdPreviewSurface constants under ambient light. 16 px/unit.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(x):
    return img.getpixel(int(96 + x * 16), 32)

r, g, b, a = at(-4.5)
assert abs(r - 0.5) < 0.05 and g < 0.05 and b < 0.05 and a == 1.0, f"red diffuse: {(r, g, b, a)}"
r, g, b, a = at(-1.5)
assert g > 1.9 and r < 0.1 and b < 0.1, f"green emission: {(r, g, b, a)}"
r, g, b, a = at(1.5)
assert abs(a - 0.5) < 0.05 and b > 0.2 and r < 0.05, f"half opacity blue: {(r, g, b, a)}"
# Rough gold (roughness 0.8) in the uniform light: Karma 22 0.279 0.217 0.062. The specular lobe is single-scattering GGX (0.250);
# Cycles' multiple-scattering GGX, used before, gave 0.422.
r, g, b, a = at(4.5)
assert r > g > b and 0.22 < r < 0.32 and a == 1.0, f"gold metal: {(r, g, b, a)}"
print("M04_preview_surface OK")
