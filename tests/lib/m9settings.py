"""Measures of the M09 render-settings scenes (layout in tools/make_m9_settings_scenes.py): 16 px per unit, centre (96, 64)."""
import numpy as np

from exrlayers import read_layers

SPHERES = {"s0": (24, 32), "s1": (72, 32), "s3": (120, 96), "s4": (168, 96)}
CURVES = {"c0": 120, "c1": 168}  # x of the vertical segment, y from 24 to 40
POINTS = {"p0": (24, 96), "p1": (72, 96)}


def measure(path):
    """{name: value}: alpha at each sphere's centre; each curve's coverage (mean alpha within 1 unit of it) and how much brighter
    its right edge is than its left edge (about 1 for a flat ribbon, much more for a round tube lit from the right); the
    same right/left ratio for each point, 6 to 9 px from its centre."""
    C = read_layers(path)[0]["C"]
    mean = lambda x0, x1, y0, y1: C[y0:y1, x0:x1].reshape(-1, C.shape[2]).mean(axis=0)
    out = {}
    for n, (x, y) in SPHERES.items():
        out[n + " alpha"] = mean(x - 4, x + 4, y - 4, y + 4)[3]
    for n, x in CURVES.items():
        out[n + " coverage"] = mean(x - 16, x + 16, 24, 40)[3]
        left, right = mean(x - 5, x - 2, 26, 38)[0], mean(x + 2, x + 5, 26, 38)[0]
        out[n + " right/left"] = right / max(left, 1e-4)
    for n, (x, y) in POINTS.items():
        left, right = mean(x - 9, x - 6, y - 3, y + 3)[0], mean(x + 6, x + 9, y - 3, y + 3)[0]
        out[n + " right/left"] = right / max(left, 1e-4)
    return out
