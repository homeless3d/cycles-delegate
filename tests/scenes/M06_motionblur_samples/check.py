# hython check: Karma's sample counts for motion blur. Karma 22, measured with one object per row over a shutter of one frame centred on frame 2:
#  - samplesfromstage on (the default): the stage's time samples inside the shutter are used (and the interpolated ends) and `xformsamples`
#    is ignored, even 1. Positions of points (`geosamples`) are the same, except that `geosamples` 1 ends the blur of points (velocity blur is
#    not affected by either count).
#  - samplesfromstage off: that many samples (1 is the frame itself, N >= 2 spread uniformly from shutter open to close, interpolated linearly
#    between them) taken from the stage's animation. Two samples are open and close only, so a peak at the frame between them is missed.
# Columns each row sweeps (alpha > 0.02) are Karma 22's. Rows with `_cycles` use primvars:cycles:object:xform_samples / geo_samples /
# samples_from_stage, which Karma does not read: they must give what the Karma-named rows give.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import motion_common
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 320)

# x_*: a square going out and back, centre x = -3, 0, -3 at frames 1.5, 2, 2.5 (xi_*: only the samples at frames 1, 2, 3, x = -4, 0, -4)
# d_*: the right edge of a quad goes -4, 4, -4 the same way (di_*: samples at frames 1, 2, 3); the left edge stays at x = -5
# t_*: a square with a peak at the frame, x = -10 |t - 2|, sampled every tenth of a frame: n samples show how far from the frame the nearest one is
motion_common.check_rows("M06_motionblur_samples", img, 8.9, {
    "x_n2": (39, 56),            # open and close both at x = -3
    "x_n3": (41, 102),           # open, middle, close
    "x_n5": (40, 103),
    "x_n1": (86, 104),           # the frame itself, sharp
    "x_stage_n1": (40, 103),     # from the stage: the count is ignored
    "x_n2_cycles": (39, 56),     # Karma does not read the name (it blurs 41..102)
    "xi_n2": (55, 72),           # the stage only has samples at frames 1, 2, 3: open and close are x = -2
    "xi_n3": (56, 103),
    "d_g2": (15, 32),            # open and close: the right edge at -4
    "d_g3": (15, 158),
    "d_g1": (15, 161),
    "d_stage_g1": (14, 160),     # from the stage but geosamples 1: no deformation blur
    "di_g2": (15, 96),
    "di_g3": (15, 159),
    "d_g2_cycles": (15, 32),     # Karma does not read the name (it blurs 15..160)
    "v_g1": (64, 127),           # velocity blur ignores both counts
    "t_n4": (8, 77),             # samples at 0, 1/3, 2/3, 1 of the shutter: the nearest one is 1/6 of a frame from the frame
    "t_n6": (9, 88),             # 0, 0.2, 0.4 ..: 0.1 of a frame
})
print("M06_motionblur_samples OK")
