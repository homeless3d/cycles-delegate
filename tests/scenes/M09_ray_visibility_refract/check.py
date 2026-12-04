# hython check: per-ray visibility with refraction. A green sphere behind a glass pane (standard surface, transmission 1),
# seen through the pane. Karma 22 (green minus red of the region behind the pane): 0.50 by default, 0.00 with "-refract",
# 0.50 with "-primary" and with "refract" (the camera does not see the sphere, but rays that went through the glass do).
# Cycles measured 0.46 by default. Cycles has one bit for all transmission: Karma's `refract` is the only token read.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9props import box_mean
from m9vis import table, variants

W, H = 128, 96
BEHIND = (int(.2 * W), int(.42 * W), int(.25 * H), int(.55 * H))
METRICS = dict(behind_pane=lambda L: box_mean(L, "C", BEHIND)[1] - box_mean(L, "C", BEHIND)[0])
EXPRESSION = {"norefract": "-refract", "noprimary": "-primary", "refractonly": "refract", "primary": "primary", "empty": ""}
# present (Y) when green minus red is above 0.25 (about half of the default)
TRUTH = {"norefract": False, "noprimary": True, "refractonly": True, "primary": False, "empty": False}

default = METRICS["behind_pane"](read_layers(sys.argv[1])[0])
rows = {"default": {"behind_pane": default}}
rows.update(variants(HERE, "test", EXPRESSION, METRICS, cycles=("noprimary",)))
print(table(rows, ["behind_pane"]))
assert default > 0.25, f"the sphere behind the pane: {default}"
wrong = [f"{t}: {rows[t]['behind_pane']:.3f}, Karma {'seen' if want else 'gone'}" for t, want in TRUTH.items() if (rows[t]["behind_pane"] > 0.25) != want]
assert not wrong, "\n".join(wrong)
print("M09_ray_visibility_refract OK")
