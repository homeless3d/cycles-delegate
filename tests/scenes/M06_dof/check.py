# hython check: depth of field. Three thin vertical bars at 50, 100 (focus) and 200 cm from a 50 mm
# f/1.4 camera focused at 100 cm, in a scene measured in centimetres (metersPerUnit 0.01): the lens
# values only come out right if the tenths-of-a-unit and stage units are both converted.
# The widths are the extent of each bar's red channel (above 20 % of its peak) on the middle row.
# Karma H21 measures 7 / 2 / 4 px for the same scene; Cycles' thin-lens model matches within a pixel.
# Thin-lens prediction: blur diameter 2 * A * |1 - d / F| with A = 50 / (2 * 1.4) mm.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 128)
row = [img.getpixel(x, 64)[0] for x in range(128)]

def extent(lo, hi):
    peak = max(row[lo:hi])
    cols = [x for x in range(lo, hi) if row[x] > 0.2 * peak]
    return cols[-1] - cols[0] + 1, (cols[0] + cols[-1]) / 2, peak

near, focus, far = extent(8, 40), extent(50, 80), extent(96, 120)
print("near", near, "focus", focus, "far", far)
assert 6 <= near[0] <= 8, f"near bar blur {near[0]} px, expected ~7"
assert 1 <= focus[0] <= 3, f"focused bar {focus[0]} px, expected ~2"
assert 3 <= far[0] <= 5, f"far bar blur {far[0]} px, expected ~4"
assert abs(near[1] - 19.5) <= 1 and abs(focus[1] - 63.5) <= 1 and abs(far[1] - 108.5) <= 1.5, "bars moved"
assert focus[2] > 1.2 * near[2], "the focused bar must be the brightest"
print("M06_dof OK")
