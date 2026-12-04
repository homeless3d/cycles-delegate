# hython check: the Geometry settings of curves and points (primvars:cycles:object:width_scale, curve_basis and curve_samples, with
# Karma's width_scale and curve_basis as aliases) and the width of curves and points that have none. 64 x 48 px, the strand patch of
# M09_hair_shading with a standard surface (0.5, 0.3, 0.1) and widths 0.03, three points to the left.
# Karma 22 (the same scene with the attribute set), mean R G B and alpha of the strands (x 19..44, y 12..22):
#   widths 0.03                   0.240 0.172 0.108  0.800
#   width_scale 2                 0.262 0.178 0.097  0.850     (Karma ignores the Cycles names)
#   curve_basis 1 (linear)        0.227 0.164 0.104  0.814
#   curve_basis 4 (catmullRom)    0.239 0.171 0.106  0.799
#   curve_basis 2 (bezier)        as the default: six control points are not a Bezier curve (4 + 3k), so the topology's basis stays
#   no widths                     0.431 0.264 0.098  1.000     Karma's width is 1 (the same as widths 1; Cycles used 0.1 before)
# The points: pixels redder than blue (the points and the strands) in x 0..28, y 17..38: 130 as authored, 223 with width_scale 2,
# 310 with width_scale 3 (as widths 1.2) and 272 without widths (as widths 1).
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9hair import compare, region
from m9props import over_prim, over_prims, render_layers


def const(kind, name, value):
    return f'        {kind} primvars:{name} = {value} (interpolation = "constant")'


def hair(tag, *lines):
    return render_layers(HERE, "", tag, prims=over_prim("hair", "\n".join(lines)))


def points(tag, *lines):
    return render_layers(HERE, "", tag, prims=over_prim("points", "\n".join(lines)))


def red_pixels(layers):
    box = layers["C"][int(.35 * 48):int(.8 * 48), 0:int(.45 * 64)]
    return int(((box[..., 0] - box[..., 2]) > 0.05).sum())


layers, _ = read_layers(sys.argv[1])
assert layers["C"].shape == (48, 64, 4)
DEFAULT = (0.240, 0.172, 0.108)
ALPHA = {"default": 0.800, "width_scale 2": 0.850, "linear": 0.814, "catmullRom": 0.799, "no widths": 1.000}
renders = {
    "default": (layers, DEFAULT),
    "width_scale 2": (hair("ws_karma", const("float", "karma:object:width_scale", 2)), (0.262, 0.178, 0.097)),
    "linear": (hair("basis_karma_1", const("int", "karma:object:curve_basis", 1)), (0.227, 0.164, 0.104)),
    "catmullRom": (hair("basis_karma_4", const("int", "karma:object:curve_basis", 4)), (0.239, 0.171, 0.106)),
    "bezier (invalid)": (hair("basis_karma_2", const("int", "karma:object:curve_basis", 2)), DEFAULT),
    "no widths": (hair("nowidth", "        float[] widths = None"), (0.431, 0.264, 0.098)),
}
# Cycles' standard surface is about 10 percent brighter than Karma's on this orange (M04 allows 12): the default is compared at
# 15 percent, the others relative to it (their colour scaled by Karma's default over Cycles')
rows = {name: (region(L), want) for name, (L, want) in renders.items()}
scale = np.array(DEFAULT) / rows["default"][0][:3]
bad = compare({"default": rows["default"]}, rtol=0.15)
rest = {name: (np.append(got[:3] * scale, got[3]), want) for name, (got, want) in rows.items() if name != "default"}
bad += compare(rest)
for name, want in ALPHA.items():
    got = rows[name][0][3]
    if abs(got - want) > 0.04:
        bad.append(f"{name}: alpha {got:.3f}, Karma 22 {want:.3f}")

# The Cycles names give the same image as Karma's: width_scale, and curve_basis as a token
for label, cycles, karma in (("width_scale", [const("float", "cycles:object:width_scale", 2)], renders["width_scale 2"][0]),
                             ("curve_basis", [const("token", "cycles:object:curve_basis", '"linear"')], renders["linear"][0]),
                             ("catmullRom", [const("token", "cycles:object:curve_basis", '"catmullRom"')], renders["catmullRom"][0])):
    got = region(hair("cycles_" + label.replace(" ", "_"), *cycles))
    if not np.allclose(got, region(karma), atol=1e-3):
        bad.append(f"{label} with the Cycles attribute: {got}, with Karma's {region(karma)}")
# curve_samples changes the tessellation, not the shape
for samples in (2, 24):
    got = region(hair(f"samples_{samples}", const("int", "cycles:object:curve_samples", samples)))
    if abs(got[3] - rows["default"][0][3]) > 0.04 or np.abs(got[:3] - rows["default"][0][:3]).max() > 0.02:
        bad.append(f"curve_samples {samples}: {got}, default {rows['default'][0]}")

# Points
counts = {"as authored": red_pixels(layers)}
counts["width_scale 2"] = red_pixels(points("pts_ws2", const("float", "karma:object:width_scale", 2)))
counts["width_scale 3"] = red_pixels(points("pts_ws3", const("float", "cycles:object:width_scale", 3)))
counts["no widths"] = red_pixels(points("pts_nowidth", "        float[] widths = None"))
karma = {"as authored": 130, "width_scale 2": 223, "width_scale 3": 310, "no widths": 272}
for name, n in counts.items():
    print("%-14s points+strands pixels %4d  Karma 22 %4d" % (name, n, karma[name]))
    if abs(n - karma[name]) > max(0.1 * karma[name], 8):
        bad.append(f"points, {name}: {n} pixels, Karma 22 {karma[name]}")
assert not bad, "\n".join(bad)
print("M09_curve_overrides OK")
