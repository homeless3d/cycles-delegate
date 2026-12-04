# hython check: Fix Shadow Terminator (karma:object:smoothp; scene.usda, tools/make_m9_settings_scenes.py). Two coarse spheres, 96 px
# apart; the left one takes smoothp 0 from the render settings, the right one authors 1. A wedge is a pixel black on the left sphere and
# lit at the same place on the right one: the faces past the terminator shadowing themselves.
# Measured with Karma 22 (32 spp): black share of the silhouette left 27.9 %, right 23.6 % (23.6 % on both with the settings' 1);
# 154 wedge pixels (none with the settings' 1). The delegate: 28.4 %, 23.6 %, 176 wedge pixels covering all of Karma's (IoU 0.88).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

C = read_layers(sys.argv[1])[0]["C"]
left, right = C[:, 0:96], C[:, 96:192]


def black_share(half):
    inside = half[..., 3] > 0.5
    return 100.0 * (inside & (half[..., 0] < 0.01)).sum() / inside.sum()


wedges = int(((left[..., 3] > 0.5) & (right[..., 3] > 0.5) & (left[..., 0] < 0.01) & (right[..., 0] > 0.02)).sum())
lb, rb = black_share(left), black_share(right)
assert abs(lb - 27.9) < 1.5, f"left sphere (smoothp 0 from the settings) black {lb:.1f} %, Karma 22 27.9 %"
assert abs(rb - 23.6) < 1.5, f"right sphere (its own smoothp 1) black {rb:.1f} %, Karma 22 23.6 %"
assert 110 <= wedges <= 210, f"{wedges} terminator wedge pixels, Karma 22 154"
print("M09_smoothp OK")
