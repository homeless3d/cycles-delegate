# hython check: Karma's Motion Blur Style (primvars:karma:object:blurstyle, or primvars:cycles:object:blur_style = linear | rotation).
# Bars 3 x 0.3 turn from -90 to +90 degrees over frames 1..3, the shutter of one frame centred on frame 2 sweeps -45 .. 45. Rotation blur
# (the default) keeps the bar's length; Linear Blur interpolates the matrices of the samples, so the bar shrinks half way between them, with
# 2 samples (the ends of the shutter) down to cos 45. A point `r` units from the bar's centre at angle `a` is covered if the bar passes over
# it at any time; the table lists r = 0.4, 0.8, 1.2, 1.45 and a = 0, 15, 30, 45, 60 degrees (a '.' is a point on the edge, where Karma 22 and
# Cycles disagree by a pixel). Karma 22 gives these tables, except for linear_n2_cycles, which is its linear_n2 under the Cycles-specific names
# Karma does not read. A bar with blur off or one sample is the bar at the frame: horizontal.
import math
import os
import sys

import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 288)

ROTATION = "11111 1111. 11110 11110"
LINEAR_2 = "11111 1111. 00110 00010"
SHARP = "11100 11000 10000 10000"
BARS = {
    "default": (-4, 5, ROTATION),
    "linear": (0, 5, "11111 11110 11110 1.010"),
    "rotation": (4, 5, ROTATION),
    "linear_n3": (-4, 0, "11111 11110 11110 10010"),
    "linear_n2": (0, 0, LINEAR_2),
    "rotation_n2": (4, 0, "11111 11110 11110 11110"),
    "linear_n2_cycles": (-4, -5, LINEAR_2),
    "linear_n2_off": (0, -5, SHARP),
    "rotation_n1": (4, -5, SHARP),
}
for name, (cx, cy, table) in BARS.items():
    for r, want in zip((0.4, 0.8, 1.2, 1.45), table.split()):
        for angle, expected in zip((0, 15, 30, 45, 60), want):
            if expected == ".":
                continue
            px = round(96 + 16 * (cx + r * math.cos(math.radians(angle))))
            py = round(144 - 16 * (cy + r * math.sin(math.radians(angle))))
            got = 1 if img.getpixel(px, py)[3] > 0.02 else 0
            assert got == int(expected), f"{name}: the point at r={r} a={angle} deg is {'covered' if got else 'empty'}, expected {'covered' if expected == '1' else 'empty'}"
print("M06_motionblur_style OK")
