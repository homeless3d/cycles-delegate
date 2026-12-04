# hython check: the `st` of meshes that have none. 16 px/unit, 224x96, centre (112, 48). The pixel is (s, t, 0).
# Karma 22 gives a mesh with no `st` the parametric coordinates of each face (measured on the control mesh of NURBS patches,
# M02_nurbs_st, whose quads are the same case): 0..1 across every face, (0,0) (1,0) (1,1) (0,1) round a quad. Karma 21 reads
# (0, 0). The triangle ((0,0) (1,0) (0,1)) and the Catmull-Clark plane follow the same rule here but were not measured in
# Karma 22 (pending: the comparison page renders this scene with it); faces with more than 4 corners get no tile.
# A mesh with a `uv` primvar and no `st` gets the tiles too, as `st`. This check passes on Karma 22's image for the quads.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (224, 96)


def centre(x, y):
    # world coordinates of the centre of the pixel containing (x, y)
    return (math.floor(112 + x * 16) + 0.5 - 112) / 16, (48 - math.floor(48 - y * 16) - 0.5) / 16


def st(x, y):
    p = img.getpixel(int(math.floor(112 + x * 16)), int(math.floor(48 - y * 16)))
    assert p[3] > 0.99, f"({x}, {y}) is not covered"
    return p[0], p[1]


def expect(name, x, y, want):
    got = st(x, y)
    assert abs(got[0] - want[0]) < 0.03 and abs(got[1] - want[1]) < 0.03, \
        f"{name} at ({x}, {y}): st ({got[0]:.3f}, {got[1]:.3f}), expected ({want[0]:.3f}, {want[1]:.3f})"


for x in (-6.2, -5.5, -4.8):
    for y in (-1.8, -0.5, 0.7, 1.8):
        cx, cy = centre(x, y)
        expect("quad", x, y, ((cx + 6.5) / 2, (cy + 2) / 4))

for x in (-3.8, -3.3, -2.7, -2.2):
    for y in (-1.8, 0.3, 1.8):
        cx, cy = centre(x, y)
        expect("two quads", x, y, ((cx + 4) % 1, (cy + 2) / 4))

for x, y in ((-1.3, -1.8), (-1.3, 0), (-1.3, 1.0), (-0.5, -1.5), (0.2, -1.8), (-0.9, 0.0)):
    cx, cy = centre(x, y)
    s, t = (cx + 1.5) / 2, (cy + 2) / 4
    assert s + t < 0.95, (x, y)
    expect("triangle", x, y, (s, t))

for x in (1.3, 2, 2.7):
    for y in (-1.8, 0.4, 1.8):
        cx, cy = centre(x, y)
        expect("uv only", x, y, ((cx - 1) / 2, (cy + 2) / 4))

for x in (3.7, 4.3, 4.7, 5.3):
    for y in (-0.8, -0.3, 0.3, 0.8):
        cx, cy = centre(x, y)
        expect("subdivided plane", x, y, ((cx - 3.5) % 1, (cy + 1) % 1))
print("M02_mesh_st OK")
