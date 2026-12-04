# hython check: silhouettes and shading. 16 px/unit, cells centred at x = -4.5, -1.5, 1.5.
# Karma does not refine Loop meshes: the loop octahedron keeps the silhouette of the control mesh
# (same as "none") but is shaded smooth (Karma centre 0.61 -> 0.46 -> 0.31 along a diagonal, a 2x
# ratio to ours because the unbound default material is darker in Karma).
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import silhouette

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(cx, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(32 - dy * 16))[3] == 1.0

checks = [
    ("none octahedron", -4.5, [(0, 0, True), (0.9, 0, True), (0.6, 0.6, False)]),
    ("loop octahedron", -1.5, [(0, 0, True), (0.9, 0, True), (0.6, 0.6, False)]),
    ("bilinear cube",    1.5, [(0, 0, True), (0.9, 0.9, True)]),
]
for name, cx, tests in checks:
    for dx, dy, expected in tests:
        got = filled(cx, dx, dy)
        assert got == expected, f"{name}: offset ({dx}, {dy}) filled={got}, expected {expected}"

def value(cx, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(32 - dy * 16))[0]

# flat shading on the "none" octahedron, smooth shading (a gradient towards the tip) on the loop one
flat = [value(-4.5, dx, dy) for dx, dy in ((0.05, 0.05), (0.2, 0.2), (0.4, 0.3))]
assert max(flat) - min(flat) < 0.05, f"none octahedron should be flat shaded: {flat}"
smooth = [value(-1.5, dx, dy) for dx, dy in ((0.05, 0.05), (0.2, 0.2), (0.4, 0.3))]
assert smooth[0] - smooth[1] > 0.06 and smooth[1] - smooth[2] > 0.15, f"loop octahedron should be smooth shaded: {smooth}"
# Areas against Karma 22 (windows overlap neighbouring objects): the Loop octahedron has the silhouette of the control mesh in Karma too
silhouette.check_areas(img, (-4.5, -1.5, 1.5), [608, 753, 1145])
print("M02_subdiv_schemes OK")
