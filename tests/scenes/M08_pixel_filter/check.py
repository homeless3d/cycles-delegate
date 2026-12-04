# hython check: pixel filter. The scene's edge sits in the middle of pixel 16 (alpha profile of row 16 =
# the filter's step response). Analytic expectations:
#  - box of width 1: pixel 16 is half covered, its neighbours are exactly 1 and 0
#  - any symmetric filter keeps the edge position: the row sums to 9.5 (the half plane starts at pixel 7)
#  - gaussian of size 2 leaks into the neighbours (Karma 21 measured 0.977 and 0.021 there), a wider one leaks more
# The calibrated profiles against Karma are in M08_filter_profile. (The Karma image of this scene is hard-edged: Karma
# resolves an AOV with one sample per pixel unless the render var has `driver:parameters:aov:husk:multiSampled`.)
# `karma:global:pixelfilter` gauss/blackman/mitchell map to Cycles gaussian/blackman_harris/gaussian with widths from
# the calibration (see renderSettings.cpp); pixelfiltersize is Karma's size in pixels.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import variant

here = os.path.dirname(os.path.abspath(__file__))


def profile(img):
    return [img.getpixel(x, 16)[3] for x in range(32)]


def check_edge(p, what):
    assert abs(sum(p) - 9.5) < 0.1, (what, sum(p))
    assert abs(p[16] - 0.5) < 0.06, (what, p[16])


box = profile(oiio.ImageBuf(sys.argv[1]))
check_edge(box, "box")
assert box[15] > 0.99 and box[17] < 0.01, box[13:20]

lines = {}
for name, value, size, low, high in (("gauss", "gauss", 2, 0.95, 0.05), ("blackman", "blackman", 4, 0.9, 0.08), ("mitchell", "mitchell", 4, 0.9, 0.08)):
    p = profile(variant.render(here, f'string karma:global:pixelfilter = "{value}"\nfloat karma:global:pixelfiltersize = {size}', name)[0])
    check_edge(p, name)
    assert low < p[15] < 0.999 and 0.001 < p[17] < high, (name, p[14:19])
    lines[name] = p

wide = profile(variant.render(here, 'string cycles:pixel_filter = "gaussian"\nfloat cycles:filter_width = 4', "wide")[0])
check_edge(wide, "wide gaussian")
assert wide[17] > lines["gauss"][17] + 0.03 and wide[14] < 0.99, (wide[13:20], lines["gauss"][13:20])
print("M08_pixel_filter OK")
