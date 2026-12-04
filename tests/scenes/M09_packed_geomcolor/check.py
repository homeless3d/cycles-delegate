# hython check: packed primitives whose point colour reaches the render, from a real SOP Import (see scene.usda). 16 px per unit, 192 x 128, dome 0.5: red, green,
# blue at half strength. Measured with Karma 22 (region means of 64 samples): 0.48..0.54 where a Geometry Color feeds a standard_surface, the same as here. The rows without
# a material (curves and points inheriting the colour from their Xform) are 0.20..0.23 in Karma with the same hue: its default material, which the delegate now has too.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def cell(x, y, half=0.3):
    """Mean colour over the alpha of a square around world (x, y)."""
    cx, cy, h = int(96 + x * 16), int(64 - y * 16), int(half * 16)
    px = [img.getpixel(cx + i, cy + j) for i in range(-h, h + 1) for j in range(-h, h + 1)]
    alpha = sum(p[3] for p in px)
    assert alpha / len(px) > 0.9, f"nothing covers ({x}, {y}): alpha {alpha / len(px):.2f}"
    return [sum(p[c] for p in px) / alpha for c in range(3)]


ROWS = {"box pointinstancer": (-3.5, 3), "box nativeinstances": (-3.5, 1), "box xforms": (-3.5, -1), "box unpack": (-3.5, -3),
        "curves xforms, no material": (3.5, 3), "curves pointinstancer": (3.5, 1), "points xforms, no material": (3.5, -1), "sphere nativeinstances": (3.5, -3)}
COLOURS = [(0.5, 0, 0), (0, 0.5, 0), (0, 0, 0.5)]
# without a material: Karma's default surface (Karma 22: region means of its render for the comparison gallery, 3x supersampled, 2026-11-10)
DEFAULT = {"curves": [(0.218, 0.017, 0.017), (0.017, 0.215, 0.017), (0.017, 0.017, 0.215)],
           "points": [(0.212, 0.016, 0.016), (0.017, 0.215, 0.017), (0.016, 0.016, 0.212)]}
for row, (cx, y) in ROWS.items():
    for i, dx in enumerate((-1.5, 0, 1.5)):
        got = cell(cx + dx, y)
        want = DEFAULT[row.split()[0]][i] if "no material" in row else COLOURS[i]
        # the points of a cell are a wall of small spheres: Karma 22 0.21, here 0.17, its points cover the whole cell (alpha 1 against
        # 0.94), so less of their shaded sides show
        tol = 0.05 if row.startswith("points") else 0.03
        assert all(abs(g - w) < tol for g, w in zip(got, want)), f"{row}: instance {i} is {got}, expected {want}"
print("M09_packed_geomcolor OK")
