# hython check: Karma's limit on shading normals, values measured with Karma 22 (Karma 21 gives the same). The quad's
# authored normal is tilted by 0, 15, 30, 45, 60, 75 degrees towards the light: up to 45 degrees it is used as it is, beyond
# that it is clamped to 45 (so 45, 60 and 75 are equal). Tilted by -105, -135, -165 degrees it points into the surface, and
# Karma shades the face with the face normal (0.0533) when the light is on the other side, as here. (With the light on the
# side the normal leans to, Karma shades such a face black; Cycles keeps the face normal.) Only faces seen from the winding's
# front side are tested; Karma treats the back side (and left handed meshes) differently, see docs/lessons.md.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (256, 32)

KARMA = [0.0533, 0.0754, 0.0924, 0.1029, 0.1029, 0.1028, 0.0533, 0.0533, 0.0533]

def at(i):
    x, y = int(128 + (i - 4) * 24), 16
    return sum(img.getpixel(x + dx, y + dy)[0] for dx in range(-3, 3) for dy in range(-3, 3)) / 36

for i, want in enumerate(KARMA):
    got = at(i)
    assert abs(got - want) < max(0.05 * want, 0.002), f"quad {i}: {got:.4f}, Karma {want}"
print("M02_normals_limit OK")
