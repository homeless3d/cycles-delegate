# hython check: meshes of triangles only with primvars per face corner (faceVarying). Houdini 22's triangulation helper hands such a mesh back
# without expanding it (a displayColor read as black, an `st` as 0); the delegate takes the values as they are. 16 px/unit, 224x96, centre
# (112, 48). Left: `st` = ((x + 6) / 4, (y + 2) / 4), the pixel is (s, t, 0). Right: displayColor red, green, blue at the lower left, lower
# right and upper right corner of a quad of two triangles, yellow at the upper left.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (224, 96)


def px(x, y):
    p = img.getpixel(int(math.floor(112 + x * 16)), int(math.floor(48 - y * 16)))
    assert p[3] > 0.99, f"({x}, {y}) is not covered"
    return p


for x, y in ((-5.5, -1.5), (-4, 0), (-2.5, 1.5), (-5.5, 1.5), (-2.5, -1.5)):
    p = px(x, y)
    cx, cy = (math.floor(112 + x * 16) + 0.5 - 112) / 16, (48 - math.floor(48 - y * 16) - 0.5) / 16
    want = ((cx + 6) / 4, (cy + 2) / 4)
    assert abs(p[0] - want[0]) < 0.04 and abs(p[1] - want[1]) < 0.04, f"st at ({x}, {y}): ({p[0]:.3f}, {p[1]:.3f}), expected {want}"

corners = {"red": ((2.3, -1.7), (1, 0, 0)), "green": ((5.7, -1.7), (0, 1, 0)), "blue": ((5.7, 1.7), (0, 0, 1)), "yellow": ((2.3, 1.7), (1, 1, 0))}
for name, ((x, y), want) in corners.items():
    p = px(x, y)
    print(name, [round(v, 3) for v in p[:3]])
    hi = [c for c in range(3) if want[c]]
    lo = [c for c in range(3) if not want[c]]
    assert all(p[c] > 0.45 for c in hi) and all(p[c] < 0.25 for c in lo), (name, p[:3])
print("M02_triangles_facevarying OK")
