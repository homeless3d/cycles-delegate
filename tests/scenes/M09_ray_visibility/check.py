# hython check: per-ray visibility (primvars:karma:object:rendervisibility, and the Cycles name primvars:cycles:object:rendervisibility)
# on a green sphere over a floor, next to a mirror wall. The scene is rendered once per expression of Karma's menu and four
# things are read, each as present (Y) or not (N):
#   ball    the sphere seen by the camera      green of the ball region
#   mirror  the sphere in the mirror           green minus red of the mirror region
#   shadow  its shadow on the floor            the floor under it is dark (0.51) when shadowed, bright (0.68 - 0.80) when not
#   bleed   green bounce light on the floor    green minus red of the floor next to it
# The Y / N decisions below are Karma 22's, measured on this scene: every one agrees (the values differ, Cycles' floor is
# brighter in both renderers' default image). `sss` has no Cycles bit and is ignored.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9props import box_mean
from m9vis import table, variants

W, H = 128, 96
box = lambda x0, y0, x1, y1: (int(x0 * W), int(x1 * W), int(y0 * H), int(y1 * H))
REGION = dict(ball=box(.42, .27, .58, .47), mirror=box(.60, .13, .68, .37), shadow=box(.50, .51, .60, .62), bleed=box(.30, .50, .40, .62))


def green(region):
    return lambda L: box_mean(L, "C", REGION[region])[1]


def green_minus_red(region):
    return lambda L: box_mean(L, "C", REGION[region])[1] - box_mean(L, "C", REGION[region])[0]


METRICS = dict(ball=green("ball"), mirror=green_minus_red("mirror"), shadow=green("shadow"), bleed=green_minus_red("bleed"))
# present when the value is above (ball, mirror, bleed) or below (shadow: dark floor) the threshold
PRESENT = dict(ball=lambda v: v > 0.8, mirror=lambda v: v > 0.12, shadow=lambda v: v < 0.62, bleed=lambda v: v > 0.035)

# Karma's menu: expression -> (ball, mirror, shadow, bleed)
TRUTH = {
    "all": "YYYY", "primary": "YNNN", "primary_shadow": "YNYN", "noprimary": "NYYY", "nodiffuse": "YYYN", "noreflect": "YNYY",
    "norefract": "YYYY", "noshadow": "YYNY", "noindirect": "YNYN", "empty": "NNNN", "shadowonly": "NNYN", "diffuseonly": "NNNY",
    "reflectonly": "NYNN",
}
EXPRESSION = {
    "all": "*", "primary": "primary", "primary_shadow": "primary|shadow", "noprimary": "-primary", "nodiffuse": "-diffuse",
    "noreflect": "-reflect", "norefract": "-refract", "noshadow": "-shadow", "noindirect": "-diffuse&-reflect&-refract&-volume&-sss",
    "empty": "", "shadowonly": "shadow", "diffuseonly": "diffuse", "reflectonly": "reflect",
}
CYCLES_NAME = ("primary_shadow", "noprimary", "empty")  # these are authored with primvars:cycles:object:rendervisibility

default_layers = read_layers(sys.argv[1])[0]
rows = {"default": {n: f(default_layers) for n, f in METRICS.items()}}
rows.update(variants(HERE, "test", EXPRESSION, METRICS, cycles=CYCLES_NAME))
print(table(rows, list(METRICS)))


def decide(values):
    return "".join("Y" if PRESENT[n](values[n]) else "N" for n in METRICS)


assert decide(rows["default"]) == "YYYY", f"default: {decide(rows['default'])}"
wrong = [f"{tag}: got {decide(rows[tag])}, Karma {truth}" for tag, truth in TRUTH.items() if decide(rows[tag]) != truth]
assert not wrong, "\n".join(wrong)
print("M09_ray_visibility OK")
