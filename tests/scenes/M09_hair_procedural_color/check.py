# hython check: the hair colour of a real Hair Procedural (see scene.usda): each strand has the pure colour of its guide. Measured with Karma 22 (region means of 64 samples, over the
# alpha): the same hue in every cell, 0.19..0.22 without a material (Karma's default material, which the delegate has too; here 0.12..0.13: the
# strands hide each other's sky more than in Karma, whose image barely shows that, also with a material) and 0.47..0.50 with the Geometry Color
# (here 0.44..0.45). husk runs the
# procedurals before the delegate (`--allowed-procedurals basic` is its default). 16 px per unit, 192 x 128.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

ROWS = {"generate": 2.7, "primcd": 0.7, "deform": -1.3, "geomcolor": -3.3}
THIRDS = [(-4.3, -1.7), (-1.3, 1.3), (1.7, 4.3)]
for row, y in ROWS.items():
    for i, (x0, x1) in enumerate(THIRDS):
        px = [img.getpixel(a, b) for a in range(int(96 + x0 * 16), int(96 + x1 * 16)) for b in range(int(64 - (y + 0.7) * 16), int(64 - (y + 0.15) * 16))]
        alpha = sum(p[3] for p in px)
        assert alpha / len(px) > 0.6, f"{row}: the strands are missing in third {i}: alpha {alpha / len(px):.2f}"
        got = [sum(p[c] for p in px) / alpha for c in range(3)]
        if row == "primcd":
            assert max(got) - min(got) < 0.02 and 0.09 < got[0] < 0.25, f"{row}: third {i} should be neutral, it is {got}"
            continue
        others = max(got[c] for c in range(3) if c != i)
        low, high = (0.35, 0.55) if row == "geomcolor" else (0.1, 0.25)  # with a material, or the default surface
        assert low < got[i] < high and others < 0.03 and others < 0.15 * got[i], f"{row}: third {i} has colour {got}"
print("M09_hair_procedural_color OK")
