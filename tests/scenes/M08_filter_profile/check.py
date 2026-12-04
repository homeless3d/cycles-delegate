# hython check: the pixel filter against Karma's. The scene (see its comment) holds four edges at x = 0, 0.25, 0.5, 0.75 inside pixel 16,
# so the alpha of rows 3 and 4 of each 8-row band gives the filter's cumulative profile every quarter pixel.
# `KARMA` is what Karma 21 gave for that scene with `karma:global:pixelfilter` / `pixelfiltersize` (pixels 13 to 19 of each band,
# 256 samples per pixel; Karma's box and Gaussian profiles come out of the closed forms, so they are not noise). Karma 22 is
# pending: the comparison page renders this scene with it. Karma spreads the samples of a pixel with the filter's distribution,
# as Cycles does, so the profiles can be compared directly. The delegate maps Karma's box and gauss of size S to Cycles' of
# width S, blackman to Cycles' Blackman-Harris of width S / 2 and mitchell (negative lobes, which Cycles lacks) to a Gaussian of
# width 0.43 S. Before the calibration Karma's gauss 2 and blackman 2 were fine and blackman was twice as wide.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import variant

here = os.path.dirname(os.path.abspath(__file__))

KARMA = {
    "box1": [[1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.25, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.75, 0.0, 0.0, 0.0]],
    "box2": [[1.0, 1.0, 0.75, 0.25, 0.0, 0.0, 0.0], [1.0, 1.0, 0.875, 0.375, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.625, 0.125, 0.0, 0.0]],
    "gauss1": [[1.0, 1.0, 0.977, 0.02, 0.0, 0.0, 0.0], [1.0, 1.0, 0.998, 0.158, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.002, 0.0, 0.0], [1.0, 1.0, 1.0, 0.84, 0.004, 0.0, 0.0]],
    "gauss2": [[1.0, 0.998, 0.842, 0.158, 0.004, 0.0, 0.0], [1.0, 1.0, 0.934, 0.309, 0.006, 0.0, 0.0], [1.0, 1.0, 0.977, 0.5, 0.021, 0.0, 0.0], [1.0, 1.0, 0.994, 0.691, 0.066, 0.0, 0.0]],
    "gauss3": [[1.0, 0.979, 0.746, 0.25, 0.023, 0.0, 0.0], [1.0, 0.99, 0.84, 0.369, 0.047, 0.002, 0.0], [1.0, 0.996, 0.91, 0.5, 0.092, 0.004, 0.0], [1.0, 1.0, 0.953, 0.629, 0.16, 0.01, 0.0]],
    "blackman1": [[1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.041, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.961, 0.0, 0.0, 0.0]],
    "blackman2": [[1.0, 1.0, 0.955, 0.045, 0.0, 0.0, 0.0], [1.0, 1.0, 0.996, 0.189, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.795, 0.004, 0.0, 0.0]],
    "blackman3": [[1.0, 1.0, 0.865, 0.125, 0.0, 0.0, 0.0], [1.0, 1.0, 0.963, 0.287, 0.002, 0.0, 0.0], [1.0, 1.0, 0.99, 0.5, 0.012, 0.0, 0.0], [1.0, 1.0, 1.0, 0.727, 0.035, 0.0, 0.0]],
    "mitchell1": [[1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.018, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.984, 0.0, 0.0, 0.0]],
    "mitchell2": [[1.0, 1.0, 0.982, 0.021, 0.0, 0.0, 0.0], [1.0, 1.0, 0.994, 0.125, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 0.883, 0.006, 0.0, 0.0]],
    "mitchell3": [[1.0, 1.0, 0.941, 0.063, 0.0, 0.0, 0.0], [1.0, 1.0, 0.984, 0.211, 0.002, 0.0, 0.0], [1.0, 1.0, 0.992, 0.5, 0.012, 0.0, 0.0], [1.0, 1.0, 1.0, 0.777, 0.016, 0.0, 0.0]],
}


def profile(img):
    return [[sum(img.getpixel(x, r)[3] for r in (8 * k + 3, 8 * k + 4)) / 2 for x in range(13, 20)] for k in range(4)]


def compare(name, got, want, mean_tol=0.012, max_tol=0.04):
    diffs = [abs(a - b) for g, w in zip(got, want) for a, b in zip(g, w)]
    mean, worst = sum(diffs) / len(diffs), max(diffs)
    assert mean < mean_tol and worst < max_tol, f"{name}: mean {mean:.4f}, max {worst:.4f}\n got  {got}\n Karma {want}"
    return mean, worst


# the scene as it is: Karma's box of size 1
compare("box1", profile(oiio.ImageBuf(sys.argv[1])), KARMA["box1"])

for name, kind, size in (("box2", "box", 2), ("gauss1", "gauss", 1), ("gauss2", "gauss", 2), ("gauss3", "gauss", 3),
                         ("blackman1", "blackman", 1), ("blackman2", "blackman", 2), ("blackman3", "blackman", 3),
                         ("mitchell1", "mitchell", 1), ("mitchell2", "mitchell", 2), ("mitchell3", "mitchell", 3)):
    img = variant.render(here, f'string karma:global:pixelfilter = "{kind}"\nfloat karma:global:pixelfiltersize = {size}', name)[0]
    mean, worst = compare(name, profile(img), KARMA[name])
    print(f"  {name}: mean {mean:.4f}, max {worst:.4f} against Karma 21")

# Cycles' own names keep Cycles' widths: gaussian of width 2 is what Karma's gauss of size 2 gives (they are the same filter),
# Blackman-Harris of width 1 is Karma's blackman of size 2, and a Karma filter with no size has Karma's default size, 2.
img = variant.render(here, 'string cycles:pixel_filter = "gaussian"\nfloat cycles:filter_width = 2', "cycles_gauss")[0]
compare("cycles gaussian 2", profile(img), KARMA["gauss2"])
img = variant.render(here, 'string cycles:pixel_filter = "blackman_harris"\nfloat cycles:filter_width = 1', "cycles_bh")[0]
compare("cycles blackman_harris 1", profile(img), KARMA["blackman2"])
# (the scene authors a size of 1: block it)
img = variant.render(here, 'string karma:global:pixelfilter = "gauss"\nfloat karma:global:pixelfiltersize = None', "default_size")[0]
compare("karma gauss, default size", profile(img), KARMA["gauss2"])
print("M08_filter_profile OK")
