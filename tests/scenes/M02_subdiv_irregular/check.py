# hython check: Catmull-Clark on irregular topology, covered area of each shape in units (16 px/unit,
# 192x96, centre (96, 48)). Karma 22 gives 3.39, 2.14 and 5.88; less the 0.039 units per unit of
# perimeter that its alpha spreads over the edge (0.25, 0.2 and 0.35 here) that is 3.14, 1.94 and 5.53:
# the delegate's exact areas below, within 2 %. The cube's creased front edges and sharp corner make
# it keep more of its square than a plain one.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 96)

def area(cx):
    total = 0.0
    for y in range(96):
        for x in range(192):
            if abs((x + 0.5 - 96) / 16 - cx) < 2.25:
                total += img.getpixel(x, y)[3]
    return total / 256

for name, cx, want in [("pentagonal prism", -4.5, 3.09), ("octahedron of triangles", 0, 1.90), ("creased cube", 4.5, 5.44)]:
    got = area(cx)
    assert abs(got - want) < 0.12, f"{name}: area {got:.2f}, expected {want}"
print("M02_subdiv_irregular OK")
