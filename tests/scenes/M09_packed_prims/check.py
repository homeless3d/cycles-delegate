# hython check: Packed Primitives through a real SOP Import in the four modes (rows from the top: pointinstancer, nativeinstances,
# xforms, unpack; three cubes of 0.8 at x = -2, 0, 2 each). 16 px per unit, 192 x 128, centre (96, 64), dome 0.5. Measured with Karma 22 (21 the same; region means of 64 samples): the same cubes in
# the same places in all four modes, red, green and blue from `Cd` (about 0.21: Karma's default surface, which the delegate now has
# too). The colours here follow that surface, the four rows must be the same picture, and the xforms
# row is the one that needs the colour inherited from the parent Xform.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def pixel(x, y):
    return img.getpixel(int(96 + x * 16), int(64 - y * 16))


ROWS = {"pointinstancer": 3, "nativeinstances": 1, "xforms": -1, "unpack": -3}
# no material: Karma's default surface under a dome of 0.5 (Karma 22: region means of its render for the comparison gallery, 3x supersampled, 2026-11-10;
# means of the four rows, which differ by 0.008 at most)
COLOURS = [(0.218, 0.017, 0.017), (0.017, 0.218, 0.017), (0.017, 0.017, 0.217)]
for mode, y in ROWS.items():
    for i, x in enumerate((-2, 0, 2)):
        r, g, b, a = pixel(x, y)
        want = COLOURS[i]
        assert a > 0.99 and all(abs(c - w) < 0.03 for c, w in zip((r, g, b), want)), f"{mode}: cube {i} is {(r, g, b, a)}, expected {want}"
        # the cube is 0.8 wide: filled 0.3 off the centre, empty 0.55 off it
        for dx, dy in ((0.3, 0.3), (-0.3, -0.3), (0.3, -0.3), (-0.3, 0.3)):
            assert pixel(x + dx, y + dy)[3] > 0.99, f"{mode}: cube {i} is not filled at ({dx}, {dy})"
        for dx, dy in ((0.55, 0), (-0.55, 0), (0, 0.55), (0, -0.55)):
            assert pixel(x + dx, y + dy)[3] < 0.01, f"{mode}: cube {i} is not empty at ({dx}, {dy})"
    for x in (-3.5, -1, 1, 3.5):
        assert pixel(x, y)[3] < 0.01, f"{mode}: something between the cubes at x = {x}"

# the four rows are the same picture
rows = {}
for mode, y in ROWS.items():
    rows[mode] = [img.getpixel(px, int(64 - y * 16) + dy) for px in range(16, 176, 3) for dy in range(-8, 9, 4)]
base = rows["pointinstancer"]
for mode, values in rows.items():
    diffs = [abs(a - b) for p, q in zip(base, values) for a, b in zip(p, q)]
    assert sum(diffs) / len(diffs) < 0.01, f"{mode} differs from pointinstancer by {sum(diffs) / len(diffs):.4f} on average"
print("M09_packed_prims OK")
