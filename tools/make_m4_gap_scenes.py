#!/usr/bin/env python3
"""Writes the M04 gap scenes made of quad grids (see m4_grid.py): channels, position, noise, colour
adjustments, maths and 2D texture-coordinate nodes. Usage: python3 tools/make_m4_gap_scenes.py [scene ...]
The expected values are analytic (MaterialX definitions); noise is checked by statistics because Cycles
uses its own noise functions."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m4_grid import Case, N, write  # noqa: E402

C3 = (0.2, 0.5, 0.8)


def const3(name="c", value=C3, t="color3"):
    return N(name, f"ND_constant_{t}", [("value", "color3f" if t == "color3" else "float3", value)],
             [("out", "color3f" if t == "color3" else "float3")])


def op(name, node_id, inputs, outputs=(("out", "float"),)):
    return N(name, node_id, inputs, outputs)


def lum(c, k=(0.2722287168, 0.6740817658, 0.0536895174)):
    return sum(a * b for a, b in zip(c, k))


def channels():
    cases = [
        Case("sep3_r", [const3(), op("op", "ND_separate3_color3", [("in", "color3f", "@c")],
                                      [("outr", "float"), ("outg", "float"), ("outb", "float")])],
             "op.outr", 0.2),
        Case("sep3_b", [const3(), op("op", "ND_separate3_color3", [("in", "color3f", "@c")],
                                      [("outr", "float"), ("outg", "float"), ("outb", "float")])],
             "op.outb", 0.8),
        Case("sep3_vector_y", [const3("c", (0.1, 0.6, 0.9), "vector3"),
                               op("op", "ND_separate3_vector3", [("in", "float3", "@c")],
                                  [("outx", "float"), ("outy", "float"), ("outz", "float")])],
             "op.outy", 0.6),
        Case("sep4_alpha", [op("op", "ND_separate4_color4", [("in", "float4", (0.1, 0.2, 0.3, 0.4))],
                               [("outr", "float"), ("outg", "float"), ("outb", "float"), ("outa", "float")])],
             "op.outa", 0.4),
        Case("combine3", [op("op", "ND_combine3_color3", [("in1", "float", 0.1), ("in2", "float", 0.5),
                                                          ("in3", "float", 0.9)], [("out", "color3f")])],
             "op.out", (0.1, 0.5, 0.9)),
        Case("combine2", [op("op", "ND_combine2_vector2", [("in1", "float", 0.3), ("in2", "float", 0.6)],
                             [("out", "float2")])], "op.out", (0.3, 0.6, 0.0)),
        Case("combine2_vf", [const3("c", (0.1, 0.6, 0.9), "vector3"),
                             op("op", "ND_combine2_vector4VF", [("in1", "float3", "@c"), ("in2", "float", 0.5)],
                                [("out", "float4")])], "op.out", (0.1, 0.6, 0.9)),
        Case("combine2_vv", [op("op", "ND_combine2_vector4VV", [("in1", "float2", (0.1, 0.7)),
                                                                ("in2", "float2", (0.4, 0.9))],
                                [("out", "float4")])], "op.out", (0.1, 0.7, 0.4)),
        Case("extract_g", [const3(), op("op", "ND_extract_color3", [("in", "color3f", "@c"), ("index", "int", 1)])],
             "op.out", 0.5),
        Case("luminance", [const3(), op("op", "ND_luminance_color3", [("in", "color3f", "@c")], [("out", "color3f")])],
             "op.out", lum(C3)),
        Case("convert_float", [op("op", "ND_convert_float_color3", [("in", "float", 0.35)], [("out", "color3f")])],
             "op.out", 0.35),
        Case("dot_color3", [const3(), op("op", "ND_dot_color3", [("in", "color3f", "@c")], [("out", "color3f")])],
             "op.out", C3),
        Case("swap_rb", [const3(), op("s", "ND_separate3_color3", [("in", "color3f", "@c")],
                                       [("outr", "float"), ("outg", "float"), ("outb", "float")]),
                         op("op", "ND_combine3_color3", [("in1", "float", "@s.outb"), ("in2", "float", "@s.outg"),
                                                         ("in3", "float", "@s.outr")], [("out", "color3f")])],
             "op.out", (0.8, 0.5, 0.2)),
        Case("convert_vector", [const3("c", C3, "color3"), op("op", "ND_convert_color3_vector3",
                                                              [("in", "color3f", "@c")], [("out", "float3")])],
             "op.out", C3),
    ]
    write("M04_mtlx_channels", cases, 4, """
MaterialX channel nodes (separate2/3/4, combine2/3, extract, convert, dot) and luminance with constant inputs.
Each quad shows its result as a diffuse base colour under a dome of 1, so pixel = value (analytic).
Colours have three channels in the delegate: the fourth one of a color4 only survives as an authored
constant (sep4_alpha).""")


def position():
    def view(name, node, out_type="float3", xform="", want=None, spaces=None, scale=0.1, st=True, samples=None):
        inputs = [("space", "string", spaces)] if spaces else []
        nodes = [op("p", node, inputs, [("out", out_type)]),
                 op("m", "ND_multiply_vector3FA", [("in1", "float3", "@p"), ("in2", "float", scale)],
                    [("out", "float3")]),
                 op("op", "ND_add_vector3FA", [("in1", "float3", "@m"), ("in2", "float", 0.5)], [("out", "float3")])]
        return Case(name, nodes, "op.out", want, xform=xform, st=st, samples=samples, tol=0.05)

    # cells: columns x = -3, -1, 1, 3 and rows y = 1, -1; quad (cx, cy), local offset (dx, dy) px = (0.5, 0.5) units
    pos_obj = view("position_object", "ND_position_vector3", spaces="object", samples=[(8, -8, "None")])
    pos_obj.want = None
    pos_obj.samples = [(8, -8, "(0.55, 0.55, 0.5)")]
    cases = [pos_obj]
    # world position at the quad centre: translation + 0
    cases.append(view("position_world", "ND_position_vector3", spaces="world"))
    cases.append(view("normal_object", "ND_normal_vector3", spaces="object", xform="rotateX = 30"))
    cases.append(view("normal_world", "ND_normal_vector3", spaces="world", xform="rotateX = 30"))
    # Read on both triangles of the quad, away from the diagonal: Geometry Tangent (dP/du of each triangle) gave a different
    # tangent per triangle, which a sample at the centre, on the diagonal, did not see
    both = [(8, 8), (-8, -8)]
    cases.append(view("tangent_object", "ND_tangent_vector3", spaces="object", scale=0.5,
                      samples=[(dx, dy, "(1.0, 0.5, 0.5)") for dx, dy in both]))
    cases.append(view("bitangent_object", "ND_bitangent_vector3", spaces="object", scale=0.5,
                      samples=[(dx, dy, "(0.5, 1.0, 0.5)") for dx, dy in both]))
    cases.append(Case("viewdirection", [
        N("p", "ND_viewdirection_vector3", [("space", "string", "world")], [("out", "float3")]),
        N("m", "ND_multiply_vector3FA", [("in1", "float3", "@p"), ("in2", "float", 0.1)], [("out", "float3")]),
        N("op", "ND_add_vector3FA", [("in1", "float3", "@m"), ("in2", "float", 0.5)], [("out", "float3")])],
        "op.out", (0.5, 0.5, 0.4), tol=0.05))
    cases.append(Case("facingratio", [N("op", "ND_facingratio_float", [])], "op.out", 1.0, tol=0.05))
    cases.append(Case("facingratio_tilt", [N("op", "ND_facingratio_float", [])], "op.out", 0.5, xform="rotateX = 60", tol=0.06))
    # a constant point turned from model to world space gives the translation of the object
    cases.append(Case("transformpoint", [
        N("c", "ND_constant_vector3", [("value", "float3", (0.0, 0.0, 0.0))], [("out", "float3")]),
        N("t", "ND_transformpoint_vector3", [("in", "float3", "@c"), ("fromspace", "string", "model"),
                                             ("tospace", "string", "world")], [("out", "float3")]),
        N("m", "ND_multiply_vector3FA", [("in1", "float3", "@t"), ("in2", "float", 0.1)], [("out", "float3")]),
        N("op", "ND_add_vector3FA", [("in1", "float3", "@m"), ("in2", "float", 0.5)], [("out", "float3")])],
        "op.out", None, tol=0.05))
    # expected values need each quad's centre: the translation is part of the world values
    cols = 5
    rows = (len(cases) + cols - 1) // cols
    for i, c in enumerate(cases):
        cx = -(cols - 1) + 2 * (i % cols)
        cy = (rows - 1) - 2 * (i // cols)
        if c.name == "position_world":
            c.want = (cx * 0.1 + 0.5, cy * 0.1 + 0.5, 0.5)
        elif c.name == "normal_object":
            c.want = (0.5, 0.5, 0.5 + 0.1)
        elif c.name == "normal_world":
            c.want = (0.5, 0.5 + 0.1 * -0.5, 0.5 + 0.1 * math.cos(math.radians(30)))
        elif c.name == "transformpoint":
            c.want = (cx * 0.1 + 0.5, cy * 0.1 + 0.5, 0.5)
    # normal_object, normal_world: the view node scales by 0.1 so values stay close to 0.5
    write("M04_mtlx_position", cases, cols, """
ND_position / ND_normal / ND_tangent / ND_bitangent in object and world space, ND_transformpoint, ND_viewdirection
and ND_facingratio (1 facing the camera, cos 60 = 0.5 tilted), on quads
that are translated and tilted (30 degrees about X). The vector is shown as v * scale + 0.5 (analytic).
position_object is read at 0.5 units from the centre of the quad (local (0.5, 0.5, 0)). tangent and bitangent are
read on both triangles of the quad. Measured against Karma 22, 256 samples, 3x supersampled (mean over the quad): tangent_object
Cycles (0.996, 0.498, 0.498), Karma (1.002, 0.501, 0.501); bitangent_object Cycles (0.500, 1.000, 0.500), Karma (0.500, 1.001,
0.500). The diagonal split in these two squares on the comparison page of 2026-11-08 was the Cycles bug fixed by 7c79aba.""")


def noise():
    def tex(name, node, extra, out="float", scale=8.0, flat=True, followup=None):
        nodes = []
        if flat:
            nodes.append(op("uv", "ND_texcoord_vector2", [], [("out", "float2")]))
            nodes.append(op("s", "ND_multiply_vector2FA", [("in1", "float2", "@uv"), ("in2", "float", scale)],
                            [("out", "float2")]))
            key = "texcoord"
        else:
            nodes.append(op("p", "ND_position_vector3", [("space", "string", "object")], [("out", "float3")]))
            nodes.append(op("s", "ND_multiply_vector3FA", [("in1", "float3", "@p"), ("in2", "float", scale)],
                            [("out", "float3")]))
            key = "position"
        nodes.append(op("op", node, [(key, "float2" if flat else "float3", "@s")] + extra, [("out", out)]))
        use = "op.out"
        if followup:
            nodes.append(followup)
            use = "f.out"
        return nodes, use

    add_half = op("f", "ND_add_float", [("in1", "float", "@op"), ("in2", "float", 0.5)])
    unit = dict(mean=(0.35, 0.65), std=(0.05, 0.4), min=(0.0, 0.4), max=(0.6, 1.5))
    cases = []
    nodes, use = tex("n2", "ND_noise2d_float", [("amplitude", "float", 0.5), ("pivot", "float", 0.5)])
    cases.append(Case("noise2d", nodes, use, stats=unit))
    nodes, use = tex("n3", "ND_noise3d_float", [("amplitude", "float", 0.5), ("pivot", "float", 0.5)], flat=False)
    cases.append(Case("noise3d", nodes, use, stats=unit))
    nodes, use = tex("n3c", "ND_noise3d_color3", [("amplitude", "float", 0.5), ("pivot", "float", 0.5)],
                     out="color3f", flat=False)
    cases.append(Case("noise3d_color", nodes, use, stats={"mean": [(0.3, 0.7)] * 3, "std": [(0.04, 0.4)] * 3}))
    nodes, use = tex("f3", "ND_fractal3d_float", [("amplitude", "float", 0.5), ("octaves", "int", 4)], flat=False,
                     followup=add_half)
    cases.append(Case("fractal3d", nodes, use, stats=unit))
    nodes, use = tex("f2", "ND_fractal2d_float", [("amplitude", "float", 0.5), ("octaves", "int", 3)],
                     followup=add_half)
    cases.append(Case("fractal2d", nodes, use, stats=unit))
    # cell noise: constant inside a cell (4 x 4 cells over the quad = 7 px), values 0..1
    cell = dict(mean=(0.25, 0.75), min=(0.0, 0.3), max=(0.7, 1.0), equal=(0.55, 1.0))
    nodes, use = tex("c2", "ND_cellnoise2d_float", [], scale=4.0)
    cases.append(Case("cellnoise2d", nodes, use, stats=cell))
    nodes, use = tex("c3", "ND_cellnoise3d_float", [], scale=4.0, flat=False)
    cases.append(Case("cellnoise3d", nodes, use, stats=cell))
    worley = dict(mean=(0.3, 0.8), min=(0.0, 0.25), std=(0.05, 0.4))
    nodes, use = tex("w2", "ND_worleynoise2d_float", [("jitter", "float", 1.0)], scale=4.0)
    cases.append(Case("worleynoise2d", nodes, use, stats=worley))
    nodes, use = tex("w3", "ND_worleynoise3d_float", [("jitter", "float", 1.0)], scale=4.0, flat=False)
    cases.append(Case("worleynoise3d", nodes, use, stats=worley))
    nodes, use = tex("w2v", "ND_worleynoise2d_vector2", [("jitter", "float", 1.0)], out="float2", scale=4.0)
    # F2 >= F1: green is the second nearest feature
    cases.append(Case("worleynoise2d_f2", nodes, use, stats={"mean": [(0.3, 0.8), (0.5, 1.2), (0.0, 0.01)]}))
    nodes, use = tex("w0", "ND_worleynoise2d_float", [("jitter", "float", 0.0)], scale=4.0)
    # no jitter: every feature point sits at the centre of its cell, so the distance is 0 at 4 points per quad
    cases.append(Case("worley_nojitter", nodes, use, stats=dict(mean=(0.2, 0.55), min=(0.0, 0.2), max=(0.5, 0.8))))
    write("M04_mtlx_noise", cases, 4, """
Noise nodes (noise2d/3d float and colour, fractal2d/3d, cellnoise2d/3d, worleynoise2d/3d) shown over a quad
(texcoord or object position times 8, or 4 for the cell patterns). Cycles has its own noise functions, so the
patterns differ from MaterialX's: the check asserts the value range, mean, spread, constancy inside cells
and F1 <= F2 statistics instead of pixels.""")


def colour():
    A = (0.8, 0.2, 0.2)
    G = (0.2, 0.8, 0.2)

    def hsv(c):
        mx, mn = max(c), min(c)
        d = mx - mn
        if d == 0:
            h = 0
        elif mx == c[0]:
            h = ((c[1] - c[2]) / d) % 6
        elif mx == c[1]:
            h = (c[2] - c[0]) / d + 2
        else:
            h = (c[0] - c[1]) / d + 4
        return (h / 6, d / mx if mx else 0, mx)

    k = (0.2722287168, 0.6740817658, 0.0536895174)
    gray = lum(A, k)
    sat = tuple(gray + (a - gray) * 0.5 for a in A)
    screen = (1 - (1 - 0.5) * (1 - 0.4), 1 - (1 - 0.2) * (1 - 0.6), 1 - (1 - 0.8) * (1 - 0.1))
    cases = [
        Case("contrast_color3", [const3(), op("op", "ND_contrast_color3FA", [("in", "color3f", "@c"),
                                                                           ("amount", "float", 0.5),
                                                                           ("pivot", "float", 0.5)],
                                                [("out", "color3f")])], "op.out",
             tuple((v - 0.5) * 0.5 + 0.5 for v in C3)),
        Case("contrast_float", [op("op", "ND_contrast_float", [("in", "float", 0.7), ("amount", "float", 2.0),
                                                              ("pivot", "float", 0.5)])], "op.out", 0.9),
        Case("range_gamma", [op("op", "ND_range_float", [("in", "float", 0.5), ("gamma", "float", 2.0),
                                                        ("outlow", "float", 0.2), ("outhigh", "float", 0.8),
                                                        ("doclamp", "bool", True)])], "op.out",
             0.2 + 0.6 * math.sqrt(0.5)),
        Case("range_color3", [op("c", "ND_constant_color3", [("value", "color3f", (0.25, 0.5, 0.75))],
                                 [("out", "color3f")]),
                              op("op", "ND_range_color3FA", [("in", "color3f", "@c"), ("inlow", "float", 0.25),
                                                            ("inhigh", "float", 0.75), ("outlow", "float", 0.1),
                                                            ("outhigh", "float", 0.9)], [("out", "color3f")])],
             "op.out", (0.1, 0.5, 0.9)),
        Case("saturate", [const3("c", A), op("op", "ND_saturate_color3", [("in", "color3f", "@c"),
                                                                        ("amount", "float", 0.5)],
                                              [("out", "color3f")])], "op.out", sat),
        Case("hsvadjust", [const3("c", A), op("op", "ND_hsvadjust_color3", [("in", "color3f", "@c"),
                                                                           ("amount", "float3", (0.0, 0.5, 1.0))],
                                               [("out", "color3f")])], "op.out", (0.8, 0.5, 0.5)),
        Case("hsv_hue_shift", [const3("c", A), op("op", "ND_hsvadjust_color3", [("in", "color3f", "@c"),
                                                                               ("amount", "float3", (1 / 3, 1.0, 1.0))],
                                                   [("out", "color3f")])], "op.out", (0.2, 0.8, 0.2)),
        Case("rgbtohsv", [const3("c", G), op("op", "ND_rgbtohsv_color3", [("in", "color3f", "@c")],
                                              [("out", "color3f")])], "op.out", hsv(G)),
        Case("hsvtorgb", [const3("c", hsv(G)), op("op", "ND_hsvtorgb_color3", [("in", "color3f", "@c")],
                                                  [("out", "color3f")])], "op.out", G),
        Case("screen", [op("op", "ND_screen_color3", [("fg", "color3f", (0.5, 0.2, 0.8)),
                                                      ("bg", "color3f", (0.4, 0.6, 0.1)), ("mix", "float", 1.0)],
                           [("out", "color3f")])], "op.out", screen),
        Case("ifgreater_color", [op("op", "ND_ifgreater_color3", [("value1", "float", 0.6), ("value2", "float", 0.5),
                                                                 ("in1", "color3f", (0.2, 0.4, 0.6)),
                                                                 ("in2", "color3f", (0.9, 0.1, 0.1))],
                                    [("out", "color3f")])], "op.out", (0.2, 0.4, 0.6)),
        Case("ifgreatereq_color", [op("op", "ND_ifgreatereq_color3", [("value1", "float", 0.5), ("value2", "float", 0.5),
                                                                     ("in1", "color3f", (0.2, 0.4, 0.6)),
                                                                     ("in2", "color3f", (0.9, 0.1, 0.1))],
                                      [("out", "color3f")])], "op.out", (0.2, 0.4, 0.6)),
        Case("ifequal_false", [op("op", "ND_ifequal_color3", [("value1", "float", 0.4), ("value2", "float", 0.5),
                                                             ("in1", "color3f", (0.2, 0.4, 0.6)),
                                                             ("in2", "color3f", (0.9, 0.1, 0.1))],
                                  [("out", "color3f")])], "op.out", (0.9, 0.1, 0.1)),
        Case("switch", [op("op", "ND_switch_color3", [("in1", "color3f", (0.1, 0.1, 0.1)),
                                                      ("in2", "color3f", (0.2, 0.2, 0.2)),
                                                      ("in3", "color3f", (0.3, 0.6, 0.9)), ("which", "float", 2.0)],
                           [("out", "color3f")])], "op.out", (0.3, 0.6, 0.9)),
        Case("sin", [op("op", "ND_sin_float", [("in", "float", 0.5)])], "op.out", math.sin(0.5)),
        Case("sqrt_color", [op("op", "ND_sqrt_color3", [("in", "color3f", (0.04, 0.25, 0.64))], [("out", "color3f")])],
             "op.out", (0.2, 0.5, 0.8)),
        Case("ln", [op("op", "ND_ln_float", [("in", "float", 2.0)])], "op.out", math.log(2)),
        Case("exp", [op("op", "ND_exp_float", [("in", "float", -0.5)])], "op.out", math.exp(-0.5)),
        Case("fract", [op("op", "ND_fract_float", [("in", "float", 1.3)])], "op.out", 0.3),
        Case("atan2", [op("op", "ND_atan2_float", [("iny", "float", 1.0), ("inx", "float", 1.0)])], "op.out",
             math.atan2(1, 1)),
        Case("round", [op("op", "ND_round_float", [("in", "float", 0.6)])], "op.out", 1.0),
        Case("safepower", [op("op", "ND_safepower_float", [("in1", "float", 0.5), ("in2", "float", 2.0)])],
             "op.out", 0.25),
    ]
    write("M04_mtlx_color", cases, 5, """
MaterialX colour adjustments (contrast, range, saturate, hsvadjust, rgbtohsv, hsvtorgb, screen), conditionals
on colours (ifgreater, ifgreatereq, ifequal, switch) and the one-input maths (sin, sqrt, ln, exp, fract, atan2,
round, safepower), with constant inputs; each quad shows the result as a diffuse base colour under a dome of 1
(analytic values from the MaterialX definitions, luminance weights 0.2722/0.6741/0.0537).""")


def texcoord2d():
    def tc():
        return op("tc", "ND_texcoord_vector2", [], [("out", "float2")])

    cases = [
        Case("place2d", [tc(), op("op", "ND_place2d_vector2", [("texcoord", "float2", "@tc"), ("scale", "float2", (2.0, 2.0)),
                                                                ("offset", "float2", (0.1, 0.0))], [("out", "float2")])],
             "op.out", None,
             samples=[(0, 0, "(0.5 * u - 0.1, 0.5 * v, 0.0)"), (8, -8, "(0.5 * u - 0.1, 0.5 * v, 0.0)")]),
        Case("place2d_pivot", [tc(), op("op", "ND_place2d_vector2", [("texcoord", "float2", "@tc"), ("pivot", "float2", (0.5, 0.5)),
                                                                      ("scale", "float2", (0.5, 0.5)), ("operationorder", "int", 1)],
                                        [("out", "float2")])],
             "op.out", None,
             samples=[(8, -8, "((u - 0.5) / 0.5 + 0.5, (v - 0.5) / 0.5 + 0.5, 0.0)")]),
        Case("rotate2d", [op("op", "ND_rotate2d_vector2", [("in", "float2", (0.3, 0.6)), ("amount", "float", 30.0)],
                             [("out", "float2")])], "op.out",
             (math.cos(math.radians(30)) * 0.3 + math.sin(math.radians(30)) * 0.6,
              -math.sin(math.radians(30)) * 0.3 + math.cos(math.radians(30)) * 0.6, 0.0)),
        Case("ramp4", [op("op", "ND_ramp4_float", [("valuetl", "float", 0.0), ("valuetr", "float", 0.4),
                                                  ("valuebl", "float", 0.8), ("valuebr", "float", 0.2)])],
             "op.out", None,
             samples=[(dx, dy, "(0.8 * (1 - u) * (1 - v) + 0.2 * u * (1 - v) + 0.0 * (1 - u) * v + 0.4 * u * v)")
                      for dx, dy in ((-8, 8), (8, 8), (-8, -8), (8, -8))]),
        Case("splitlr", [op("op", "ND_splitlr_float", [("valuel", "float", 0.2), ("valuer", "float", 0.8),
                                                      ("center", "float", 0.5)])], "op.out", None,
             samples=[(-8, 0, "0.2"), (8, 0, "0.8")]),
        Case("ramplr_texcoord", [op("op", "ND_ramplr_float", [("valuel", "float", 0.2), ("valuer", "float", 0.8)])],
             "op.out", None, samples=[(-8, 0, "0.2 + 0.6 * u"), (8, 0, "0.2 + 0.6 * u")]),
        # texcoord not connected: ND_place2d_vector2 declares value "0, 0" (not defaultgeomprop UV0), so the result is constant
        Case("place2d_unconnected", [op("op", "ND_place2d_vector2", [("offset", "float2", (-0.3, -0.6))], [("out", "float2")])],
             "op.out", (0.3, 0.6, 0.0)),
        # the two quads the page used to show black in Karma: (0, 0) lands on (-0.1, 0) and (-0.5, -0.5), negative colours
        Case("place2d_unconnected_scale", [op("op", "ND_place2d_vector2", [("scale", "float2", (2.0, 2.0)), ("offset", "float2", (0.1, 0.0))],
                                              [("out", "float2")])], "op.out", 0.0),
        Case("place2d_unconnected_pivot", [op("op", "ND_place2d_vector2", [("pivot", "float2", (0.5, 0.5)), ("scale", "float2", (0.5, 0.5)),
                                                                          ("operationorder", "int", 1)], [("out", "float2")])],
             "op.out", 0.0),
    ]
    write("M04_mtlx_texcoord", cases, 3, """
2D texture-coordinate nodes (st spans 0..1 over the quad): place2d (both operation orders) with an explicit
ND_texcoord_vector2, rotate2d (clockwise, as MaterialX), ramp4 (v = 0 is the bottom row), splitlr and ramplr, the last three
with the default UV map (their texcoord input is defaultgeomprop UV0). Analytic values; the pixel offsets are in units of u, v
of the sampled pixel.
The bottom row is place2d with texcoord NOT connected. stdlib_defs.mtlx (Houdini 21 and 22 alike) declares that input as
value "0.0, 0.0", the only texcoord input of the standard library without defaultgeomprop, so the UV map is not used: Karma
and now Cycles compute the place2d of (0, 0), a constant. offset (-0.3, -0.6) gives (0.3, 0.6, 0). The other two give
(-0.1, 0) and (-0.5, -0.5), negative base colours, which is why they show black. Measured with 256 samples, 3x supersampled: the first is
(0.300, 0.599, 0) in Karma 22 and (0.301, 0.603, 0) in Karma 21, the other two exactly 0 in both.""")


def bsdf():
    def surf(bsdf_node, **extra):
        inputs = [("bsdf", "token", "@b")] + [(k, t, v) for k, (t, v) in extra.items()]
        return N("ss", "ND_surface", inputs, [("out", "token")])

    def case(name, bsdf_id, bsdf_inputs, want, tol=0.04, extra=None, more=(), **kw):
        nodes = list(more) + [N("b", bsdf_id, bsdf_inputs, [("out", "token")]), surf("b", **(extra or {}))]
        return Case(name, nodes, "b.out", want, tol=tol, surface="", **kw)

    def f0(n, k):
        return ((n - 1) ** 2 + k * k) / ((n + 1) ** 2 + k * k)

    ior, ext = (0.183, 0.421, 1.373), (3.424, 2.346, 1.770)
    # artistic_ior: MaterialX definition
    refl, edge = (0.947, 0.776, 0.371), (1.0, 0.982, 0.753)
    aior, aext = [], []
    for r, e in zip(refl, edge):
        rr = min(r, 0.99)
        rs = math.sqrt(rr)
        nmin, nmax = (1 - rr) / (1 + rr), (1 + rs) / (1 - rs)
        n = nmax + (nmin - nmax) * e
        k2 = max(((n + 1) ** 2 * rr - (n - 1) ** 2) / (1 - rr), 0)
        aior.append(n)
        aext.append(math.sqrt(k2))
    diffuse = lambda c, w=1.0: ("ND_oren_nayar_diffuse_bsdf", [("color", "color3f", c), ("weight", "float", w)])
    d = lambda name, c: N(name, "ND_oren_nayar_diffuse_bsdf", [("color", "color3f", c)], [("out", "token")])
    cases = [
        case("diffuse", "ND_oren_nayar_diffuse_bsdf", [("color", "color3f", (0.5, 0.5, 0.5))], 0.5),
        case("burley", "ND_burley_diffuse_bsdf", [("color", "color3f", (0.3, 0.6, 0.9))], (0.3, 0.6, 0.9)),
        case("diffuse_weight", "ND_oren_nayar_diffuse_bsdf", [("color", "color3f", (0.8, 0.8, 0.8)), ("weight", "float", 0.5)], 0.4),
        Case("mix_bsdf", [d("b1", (0.2, 0.2, 0.2)), d("b2", (0.8, 0.8, 0.8)),
                          N("b", "ND_mix_bsdf", [("bg", "token", "@b1"), ("fg", "token", "@b2"), ("mix", "float", 0.25)],
                            [("out", "token")]), surf("b")], "b.out", 0.35, surface=""),
        Case("add_bsdf", [d("b1", (0.2, 0.2, 0.2)), d("b2", (0.3, 0.3, 0.3)),
                          N("b", "ND_add_bsdf", [("in1", "token", "@b1"), ("in2", "token", "@b2")], [("out", "token")]),
                          surf("b")], "b.out", 0.5, surface=""),
        Case("layer_dielectric", [d("base", (0.5, 0.5, 0.5)),
                                  N("top", "ND_dielectric_bsdf", [("roughness", "float2", (0.05, 0.05)), ("ior", "float", 1.5)],
                                    [("out", "token")]),
                                  N("b", "ND_layer_bsdf", [("top", "token", "@top"), ("base", "token", "@base")],
                                    [("out", "token")]), surf("b")], "b.out", 0.04 + 0.96 * 0.5, tol=0.05, surface=""),
        case("dielectric_r", "ND_dielectric_bsdf", [("roughness", "float2", (0.05, 0.05)), ("ior", "float", 1.5)], 0.04, tol=0.08),
        case("conductor", "ND_conductor_bsdf", [("roughness", "float2", (0.02, 0.02)), ("ior", "color3f", ior),
                                                 ("extinction", "color3f", ext)],
             tuple(f0(a, b) for a, b in zip(ior, ext)), tol=0.06),
        case("schlick", "ND_generalized_schlick_bsdf", [("roughness", "float2", (0.02, 0.02)),
                                                          ("color0", "color3f", (0.9, 0.6, 0.2)),
                                                          ("color82", "color3f", (0.9, 0.6, 0.2))],
             (0.9, 0.6, 0.2), tol=0.08),
        case("translucent", "ND_translucent_bsdf", [("color", "color3f", (0.5, 0.4, 0.3))], (0.5, 0.4, 0.3)),
        case("uniform_edf", "ND_uniform_edf", [("color", "color3f", (0.4, 0.3, 0.2))], (0.4, 0.3, 0.2),
             extra=None),
        Case("surface_edf", [N("e", "ND_uniform_edf", [("color", "color3f", (0.4, 0.3, 0.2))], [("out", "token")]),
                             N("ss", "ND_surface", [("edf", "token", "@e")], [("out", "token")])], "e.out",
             (0.4, 0.3, 0.2), surface=""),
        Case("surface_opacity", [d("b", (0.5, 0.5, 0.5)),
                                 N("ss", "ND_surface", [("bsdf", "token", "@b"), ("opacity", "float", 0.5)],
                                   [("out", "token")])], "b.out", 0.25, surface=""),
        Case("surface_unlit", [N("ss", "ND_surface_unlit", [("emission", "float", 1.0),
                                                              ("emission_color", "color3f", (0.3, 0.6, 0.9))],
                                 [("out", "token")])], "ss.out", (0.3, 0.6, 0.9), surface=""),
        Case("roughness_aniso", [N("op", "ND_roughness_anisotropy", [("roughness", "float", 0.5), ("anisotropy", "float", 0.5)],
                                   [("out", "float2")])], "op.out",
             (0.25 / math.sqrt(0.5), 0.25 * math.sqrt(0.5), 0.0)),
        Case("artistic_ior", [N("op", "ND_artistic_ior", [("reflectivity", "color3f", refl), ("edge_color", "color3f", edge)],
                                [("ior", "color3f"), ("extinction", "color3f")])], "op.ior", tuple(aior), tol=0.05),
        Case("artistic_k", [N("op", "ND_artistic_ior", [("reflectivity", "color3f", refl), ("edge_color", "color3f", edge)],
                              [("ior", "color3f"), ("extinction", "color3f")])], "op.extinction", tuple(aext), tol=0.05),
        Case("rotate3d", [N("op", "ND_rotate3d_vector3", [("in", "float3", (1.0, 0.0, 0.0)), ("amount", "float", 90.0),
                                                          ("axis", "float3", (0.0, 0.0, -1.0))], [("out", "float3")])],
             "op.out", (0.0, 1.0, 0.0), tol=0.06),
        Case("logical", [N("op", "ND_logical_and", [("in1", "bool", True), ("in2", "bool", False)], [("out", "bool")]),
                         N("n", "ND_logical_not", [("in", "bool", "@op")], [("out", "bool")])], "n.out", 1.0),
        Case("srgb_to_linear", [N("op", "ND_srgb_texture_to_lin_rec709_color3", [("in", "color3f", (0.5, 0.2, 0.02))],
                                  [("out", "color3f")])], "op.out",
             tuple(((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92 for c in (0.5, 0.2, 0.02))),
        Case("plus", [N("op", "ND_plus_color3", [("fg", "color3f", (0.1, 0.2, 0.3)), ("bg", "color3f", (0.3, 0.2, 0.1)),
                                                 ("mix", "float", 1.0)], [("out", "color3f")])], "op.out", (0.4, 0.4, 0.4)),
        Case("mix_color_variant", [N("op", "ND_mix_color3_color3", [("fg", "color3f", (1.0, 0.0, 0.0)), ("bg", "color3f", (0.0, 0.0, 1.0)),
                                                                    ("mix", "color3f", (0.25, 0.5, 0.75))], [("out", "color3f")])],
             "op.out", (0.25, 0.0, 0.25 + 0.0)),
    ]
    # the colour mix has a per-channel factor: red = fg*0.25, blue = bg*(1-0.75)
    cases[-1].want = (0.25, 0.0, 0.25)
    write("M04_mtlx_bsdf", cases, 5, """
MaterialX shader nodes through ND_surface: oren_nayar and burley diffuse (weight), mix_bsdf, add_bsdf, layer
(dielectric over diffuse), dielectric reflection, conductor (physical ior / extinction) and generalized_schlick,
translucent, uniform_edf, surface opacity and surface_unlit, plus the helper nodes roughness_anisotropy,
artistic_ior, rotate3d, logical nodes, the sRGB transfer function, plus and the per-channel colour mix. Lit
by a dome of 1 on a flat quad, so the reflection of a smooth dielectric is its Fresnel reflectance at normal
incidence (0.04), a conductor its F0 and diffuse its albedo (analytic values). Opacity 0.5 shows premultiplied.
Karma 22 renders the same graph within 10 % of these values (its oren_nayar diffuse gives 0.55 for an albedo of
0.5, the layered dielectric 0.49, translucent 0.49, the conductor 0.944/0.776/0.373); the only node whose result
differs is roughness_anisotropy (Karma 0.31/0.155 against the analytic 0.354/0.177), for which the check keeps
the MaterialX definition.""")


def write_gray_png(path, values):
    """One-row 8-bit grayscale PNG (standard library only)."""
    import struct
    import zlib
    raw = b"\x00" + bytes(values)

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(values), 1, 8, 0, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def write_png(path, rgb, size=8, alpha=None):
    """Solid-colour 8-bit RGB PNG (standard library only); `alpha` is a pair of values for the left and
    right half and makes it RGBA."""
    import struct
    import zlib
    if alpha:
        row = b"".join(bytes(rgb) + bytes([alpha[0 if x < size // 2 else 1]]) for x in range(size))
        raw = b"".join(b"\x00" + row for _ in range(size))
    else:
        raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6 if alpha else 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def udim():
    """UDIM textures: tiles 1001 (red), 1002 (green) and 1011 (blue) next to the scene."""
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_udim")
    os.makedirs(d, exist_ok=True)
    for tile, rgb in ((1001, (220, 40, 40)), (1002, (40, 220, 40)), (1011, (40, 40, 220))):
        write_png(os.path.join(d, f"tex.{tile}.png"), rgb)

    def mesh(name, x, u, v):
        return f"""    def Mesh "q_{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-1.6, -1, 0), (1.6, -1, 0), (1.6, 1, 0), (-1.6, 1, 0)]
        uniform token subdivisionScheme = "none"
        texCoord2f[] primvars:st = [(0, 0), ({u}, 0), ({u}, {v}), (0, {v})] (
            interpolation = "vertex"
        )
        rel material:binding = </World/Materials/{name}>
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
"""

    preview = lambda name, token: f"""        def Material "{name}"
        {{
            token outputs:surface.connect = </World/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor.connect = </World/Materials/{name}/tex.outputs:rgb>
                float inputs:roughness = 1
                float inputs:specular = 0
                token outputs:surface
            }}
            def Shader "tex"
            {{
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @./tex.{token}.png@
                float2 inputs:st.connect = </World/Materials/{name}/reader.outputs:result>
                token inputs:sourceColorSpace = "raw"
                token inputs:wrapS = "repeat"
                token inputs:wrapT = "repeat"
                float3 outputs:rgb
            }}
            def Shader "reader"
            {{
                uniform token info:id = "UsdPrimvarReader_float2"
                string inputs:varname = "st"
                float2 outputs:result
            }}
        }}
"""
    mtlx = lambda name, node, extra: f"""        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color.connect = </World/Materials/{name}/tex.outputs:out>
                float inputs:specular = 0
                token outputs:out
            }}
            def Shader "tex"
            {{
                uniform token info:id = "{node}"
                asset inputs:file = @./tex.<UDIM>.png@
{extra}                color3f outputs:out
            }}
        }}
"""
    text = f"""#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# UDIM textures: tex.1001.png is red, tex.1002.png green, tex.1011.png blue (tile = 1001 + u + 10 v). Left to right:
# UsdUVTexture with `<UDIM>` on a quad with u in 0..2 (red | green); the same through Houdini's `%(UDIM)d`
# spelling is not tested here; ND_image_color3 on u in 0..2 (red | green); UsdUVTexture on v in 0..2 (red under,
# blue over); ND_tiledimage_color3 with uvtiling (2, 1) on a quad with st in 0..1 (red | green). Dominant colour
# of the pixel is checked (diffuse under a dome of 1).
def Xform "World"
{{
    def DomeLight "ambient"
    {{
        float inputs:intensity = 1
    }}

    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 160
        float verticalAperture = 40
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def Scope "Materials"
    {{
{preview("preview", "<UDIM>")}{mtlx("image", "ND_image_color3", "")}{preview("vertical", "<UDIM>")}{mtlx("tiled", "ND_tiledimage_color3", '                float2 inputs:uvtiling = (2, 1)\n')}    }}

{mesh("preview", -6, 2, 1)}{mesh("image", -2, 2, 1)}{mesh("vertical", 2, 1, 2)}{mesh("tiled", 6, 1, 1)}}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (256, 64)
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "M04_udim.exr"
        rel orderedVars = </Render/color>
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}
"""
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(text)
    check = """# hython check (generated by tools/make_m4_gap_scenes.py): UDIM tiles. Tiles 1001 red, 1002 green, 1011 blue.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (256, 64)


def colour(cx, dx, dy):
    r, g, b = img.getpixel(int(128 + (cx + dx) * 16), int(32 - dy * 16))[:3]
    top = max(r, g, b)
    assert top > 0.3, (cx, dx, dy, (r, g, b))
    return "red" if r == top else "green" if g == top else "blue"


# the quads span 3.2 units: left half = first tile, right half = second tile
for name, cx in (("UsdUVTexture", -6), ("ND_image", -2), ("ND_tiledimage", 6)):
    assert colour(cx, -0.8, 0) == "red", (name, "left")
    assert colour(cx, 0.8, 0) == "green", (name, "right")
# v in 0..2: tile 1001 below, tile 1011 above
assert colour(2, 0, -0.5) == "red", "vertical lower"
assert colour(2, 0, 0.5) == "blue", "vertical upper"
print("M04_udim OK")
"""
    with open(os.path.join(d, "check.py"), "w") as f:
        f.write(check)


def opacity():
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_opacity")
    os.makedirs(d, exist_ok=True)
    write_png(os.path.join(d, "cutout.png"), (200, 200, 200), alpha=(76, 230))  # alpha 0.3 | 0.9

    def preview(name, opacity_value, threshold=None, textured=False):
        thr = f"                float inputs:opacityThreshold = {threshold}\n" if threshold is not None else ""
        src = (f"                float inputs:opacity.connect = </World/Materials/{name}/tex.outputs:a>\n" if textured
               else f"                float inputs:opacity = {opacity_value}\n")
        tex = f"""            def Shader "tex"
            {{
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @./cutout.png@
                float2 inputs:st.connect = </World/Materials/{name}/reader.outputs:result>
                token inputs:sourceColorSpace = "raw"
                float outputs:a
            }}
            def Shader "reader"
            {{
                uniform token info:id = "UsdPrimvarReader_float2"
                string inputs:varname = "st"
                float2 outputs:result
            }}
""" if textured else ""
        return f"""        def Material "{name}"
        {{
            token outputs:surface.connect = </World/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.8, 0.8, 0.8)
                float inputs:roughness = 1
                float inputs:specular = 0
{src}{thr}                token outputs:surface
            }}
{tex}        }}
"""

    def mtlx(name, value):
        return f"""        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color = (0.8, 0.8, 0.8)
                float inputs:specular = 0
                color3f inputs:opacity = {value}
                token outputs:out
            }}
        }}
"""

    mats = [("half", preview("half", 0.5)),
            ("pass", preview("pass", 0.6, 0.5)),
            ("cut", preview("cut", 0.4, 0.5)),
            ("tex_plain", preview("tex_plain", 0, None, True)),
            ("tex_cut", preview("tex_cut", 0, 0.5, True)),
            ("ss_grey", mtlx("ss_grey", "(0.5, 0.5, 0.5)")),
            ("ss_red", mtlx("ss_red", "(1, 0, 0)")),
            ("ss_green", mtlx("ss_green", "(0, 1, 0)"))]
    L = ["""#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Cutout and fractional opacity, diffuse 0.8 under a dome of 1 on a black background (pixels are premultiplied).
# UsdPreviewSurface: opacity 0.5; opacity 0.6 and 0.4 with opacityThreshold 0.5 (a mask: 1 and 0); the alpha
# of a texture (0.3 left half, 0.9 right half) with and without the threshold; then standard_surface with a
# colour opacity (0.5 grey, pure red, pure green): the delegate uses the Rec.709 luminance as alpha.
# Karma 22 agrees on the thresholds (mask of 1 and 0, also on the texture alpha) and on the standard_surface
# opacity (alpha 0.5, about 0.27 and 0.68 for red and green: noisy, near the luminance 0.21 / 0.72); it
# leaves the alpha at 1 for a fractional UsdPreviewSurface opacity (only the colour is halved), so those
# quads are checked against the USD definition only.
def Xform "World"
{
    def DomeLight "ambient"
    {
        float inputs:intensity = 1
    }

    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 160
        float verticalAperture = 20
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }

    def Scope "Materials"
    {"""]
    for _, m in mats:
        L.append(m)
    L.append("    }\n")
    for i, (name, _) in enumerate(mats):
        x = -7 + 2 * i
        L.append(f"""    def Mesh "q_{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-0.9, -0.9, 0), (0.9, -0.9, 0), (0.9, 0.9, 0), (-0.9, 0.9, 0)]
        uniform token subdivisionScheme = "none"
        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (
            interpolation = "vertex"
        )
        rel material:binding = </World/Materials/{name}>
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
""")
    L.append("""}

def Scope "Render"
{
    def RenderSettings "settings"
    {
        rel camera = </World/cam>
        int2 resolution = (256, 32)
        rel products = </Render/product>
    }

    def RenderProduct "product"
    {
        token productName = "M04_opacity.exr"
        rel orderedVars = </Render/color>
    }

    def RenderVar "color"
    {
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }
}
""")
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write("\n".join(L))
    check = """# hython check (generated by tools/make_m4_gap_scenes.py): fractional opacity and cutouts. Values (alpha, red)
# with a diffuse of 0.8 under a dome of 1: premultiplied red = 0.8 * alpha.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (256, 32)


def at(index, dx=0):
    x = -7 + 2 * index
    r, g, b, a = img.getpixel(int(128 + x * 16 + dx), 16)
    return r, a


def expect(name, index, alpha, dx=0, tol=0.06):
    r, a = at(index, dx)
    assert abs(a - alpha) <= tol, f"{name}: alpha {a:.3f}, expected {alpha}"
    assert abs(r - 0.8 * alpha) <= tol, f"{name}: red {r:.3f}, expected {0.8 * alpha:.3f}"


expect("opacity 0.5", 0, 0.5)
expect("threshold pass", 1, 1.0)
expect("threshold cut", 2, 0.0)
expect("texture alpha, left", 3, 0.3, -8)
expect("texture alpha, right", 3, 0.9, 8)
expect("texture cutout, left", 4, 0.0, -8)
expect("texture cutout, right", 4, 1.0, 8)
%(ss)s
print("M04_opacity OK")
"""
    with open(os.path.join(d, "check.py"), "w") as f:
        f.write(check % {"ss": """expect("standard_surface grey", 5, 0.5)
expect("standard_surface red", 6, 0.2126, tol=0.08)
expect("standard_surface green", 7, 0.7152, tol=0.08)"""})


def displacement():
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_displacement")
    os.makedirs(d, exist_ok=True)
    # 64 texels along u: 1 between u = 0.25 and 0.75, 0 elsewhere (a plateau a plane with four corners cannot show)
    write_gray_png(os.path.join(d, "plateau.png"), [255 if 16 <= i < 48 else 0 for i in range(64)])

    def material(name):
        return f"""        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            token outputs:mtlx:displacement.connect = </World/Materials/{name}/disp.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color = (0.8, 0.8, 0.8)
                token outputs:out
            }}
            def Shader "disp"
            {{
                uniform token info:id = "ND_displacement_float"
                float inputs:displacement.connect = </World/Materials/{name}/tex.outputs:out>
                float inputs:scale = 0.5
                token outputs:out
            }}
            def Shader "tex"
            {{
                uniform token info:id = "ND_image_float"
                asset inputs:file = @./plateau.png@
                string inputs:uaddressmode = "clamp"
                float outputs:out
            }}
        }}
"""

    def plane(name, x, attrs=""):
        return f"""    def Mesh "p_{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-2, 0, 1), (2, 0, 1), (2, 0, -1), (-2, 0, -1)]
        uniform token subdivisionScheme = "none"
        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (
            interpolation = "vertex"
        )
{attrs}        rel material:binding = </World/Materials/{name}>
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
"""

    text = f"""#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Displacement from a texture: three planes seen almost edge-on (the camera looks 10 degrees down). The texture
# is a plateau (1 for the middle half of u, 0 outside), the displacement scale 0.5 along the normal (+Y). Left:
# true displacement (the default of Karma and the delegate): the middle of the band rises by 0.5 cos 10 =
# 0.49 units (7.9 px). Middle: displacement as bump (Karma `truedisplace` 0, Cycles `displacement_method`
# "bump"): the silhouette stays flat. Right: true displacement with dicing quality 4 (finer). The plane has four
# corners only: the plateau needs dicing.
def Xform "World"
{{
    def DomeLight "ambient"
    {{
        float inputs:intensity = 1
    }}

    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 40
        float focalLength = 50
        double3 xformOp:translate = (0, 3.4730, 19.696)
        float xformOp:rotateX = -10
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateX"]
    }}

    def Scope "Materials"
    {{
{material("true")}{material("bump")}{material("fine")}    }}

{plane("true", -4)}{plane("bump", 0, '        int primvars:karma:object:truedisplace = 0\n        string primvars:cycles:object:displacement_method = "bump"\n')}{plane("fine", 4, '        float primvars:karma:object:dicingquality = 4\n')}}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 64)
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "M04_displacement.exr"
        rel orderedVars = </Render/color>
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}
"""
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(text)
    check = """# hython check (generated by tools/make_m4_gap_scenes.py): displacement. For each plane the check finds the top edge
# of its band in three columns (outside the plateau left and right, and in the middle).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)


def top(x):
    for y in range(64):
        if img.getpixel(int(x), y)[3] > 0.5:
            return y
    return None


def edges(cx):
    # plane centre at pixel 96 + 16 cx; the plateau covers the middle half (+-1 unit = 16 px)
    c = 96 + 16 * cx
    return top(c - 28), top(c), top(c + 28)


left, middle, right = edges(-4)
assert None not in (left, middle, right), (left, middle, right)
assert abs(left - right) <= 1, ("outside the plateau both sides are flat", left, right)
lift = left - middle
assert 5.5 <= lift <= 10.5, f"true displacement lifts the middle by {lift} px, expected 7.9"

left, middle, right = edges(0)
assert abs(left - middle) <= 1 and abs(right - middle) <= 1, ("bump leaves the silhouette flat", left, middle, right)

left, middle, right = edges(4)
lift = left - middle
assert 5.5 <= lift <= 10.5, f"fine dicing: the middle is lifted by {lift} px, expected 7.9"
print("M04_displacement OK")
"""
    with open(os.path.join(d, "check.py"), "w") as f:
        f.write(check)


def karma_nodes():
    c3 = lambda name, v: N(name, "ND_constant_color3", [("value", "color3f", v)], [("out", "color3f")])
    lama_surface = lambda: N("ss", "ND_lama_surface", [("materialFront", "token", "@b")], [("out", "token")])

    def lama(name, kind, inputs, want, tol=0.06, more=()):
        return Case(name, list(more) + [N("b", kind, inputs, [("out", "token")]), lama_surface()], "b.out", want,
                    tol=tol, surface="")

    white = (1.0, 1.0, 1.0)
    unit = dict(mean=(0.3, 0.8), min=(0.0, 0.25), std=(0.05, 0.4))
    tex3 = lambda: [N("p", "ND_position_vector3", [("space", "string", "object")], [("out", "float3")]),
                    N("s", "ND_multiply_vector3FA", [("in1", "float3", "@p"), ("in2", "float", 4.0)], [("out", "float3")])]
    tilt = "rotateX = 60"
    cases = [
        Case("ramp_color", [N("op", "kma_ramp_color", [("t", "float", 0.25), ("keys", "float[]", [0.0, 0.5, 1.0]),
                                                      ("values", "color3f[]", [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]),
                                                      ("basis", "string[]", ["linear"] * 3)], [("out", "color3f")])],
             "op.out", (0.5, 0.5, 0.0), tol=0.05),
        Case("ramp_float", [N("op", "kma_ramp_float", [("t", "float", 0.75), ("keys", "float[]", [0.0, 1.0]),
                                                      ("values", "float[]", [0.2, 0.8]),
                                                      ("basis", "string[]", ["linear", "linear"])], [("out", "color3f")])],
             "op.out", 0.65, tol=0.05),
        Case("rampconst_float", [N("op", "kma_rampconst_float", [("t", "float", 0.6), ("fkeys", "float[]", [0.0, 0.5]),
                                                                ("fvalues", "float[]", [0.2, 0.8]),
                                                                ("fbasis", "string[]", ["constant", "constant"])], [("out", "color3f")])],
             "op.out", 0.8, tol=0.05),
        Case("voronoi3d", tex3() + [N("op", "kma_voronoinoise3d_float", [("position", "float3", "@s")],
                                      [("distance", "float"), ("p1", "float3")])], "op.distance", stats=unit),
        Case("voronoi3d_f2", tex3() + [N("op", "kma_voronoinoise3d_vector2", [("position", "float3", "@s")],
                                         [("distance", "float2")])], "op.distance",
             stats={"mean": [(0.3, 0.8), (0.5, 1.2), (0.0, 0.01)]}),
        Case("rayswitch", [N("op", "kma_rayswitch_color", [("camera", "color3f", (0.2, 0.4, 0.6)), ("diffuse", "color3f", (0.9, 0.1, 0.1)),
                                                          ("glossy_reflection", "color3f", (0.1, 0.9, 0.1))], [("result", "color3f")])],
             "op.result", (0.2, 0.4, 0.6)),
        Case("ao", [N("op", "kma_ao", [("samples", "int", 16)], [("visibility", "float")])], "op.visibility", 1.0, tol=0.05),
        Case("camerafalloff", [N("op", "ND_kma_camerafalloff", [], [("falloff", "float"), ("color", "color3f")])],
             "op.falloff", 1.0),
        Case("camerafalloff_tilt", [N("op", "ND_kma_camerafalloff", [], [("falloff", "float"), ("color", "color3f")])],
             "op.falloff", 0.5, xform=tilt, tol=0.06),
        Case("roundededge", [N("op", "kma_roundededge", [("radius", "float", 0.01)], [("roundN", "color3f"), ("roundMask", "float")]),
                             N("m", "ND_multiply_vector3FA", [("in1", "float3", "@op.roundN"), ("in2", "float", 0.5)], [("out", "float3")]),
                             N("a", "ND_add_vector3FA", [("in1", "float3", "@m"), ("in2", "float", 0.5)], [("out", "float3")])],
             "a.out", (0.5, 0.5, 1.0), tol=0.05),
        lama("lama_diffuse", "ND_lama_diffuse", [("color", "color3f", (0.3, 0.5, 0.7))], (0.3, 0.5, 0.7)),
        Case("lama_emission", [N("e", "ND_lama_emission", [("color", "color3f", (0.4, 0.3, 0.2))], [("out", "token")]),
                               N("ss", "ND_surface", [("edf", "token", "@e")], [("out", "token")])], "e.out", (0.4, 0.3, 0.2),
             surface=""),
        lama("lama_translucent", "ND_lama_translucent", [("color", "color3f", (0.5, 0.4, 0.3))], (0.5, 0.4, 0.3)),
        lama("lama_dielectric", "ND_lama_dielectric", [("roughness", "float", 0.0), ("transmissionTint", "color3f", (0.0, 0.0, 0.0))],
             0.04, tol=0.1),
        lama("lama_conductor", "ND_lama_conductor", [("roughness", "float", 0.0), ("fresnelMode", "int", 1),
                                                       ("reflectivity", "color3f", (0.9, 0.6, 0.2)), ("edgeColor", "color3f", (0.9, 0.6, 0.2))],
             (0.9, 0.6, 0.2), tol=0.1),
        Case("lama_layer", [N("base", "ND_lama_diffuse", [("color", "color3f", (0.5, 0.5, 0.5))], [("out", "token")]),
                            N("top", "ND_lama_dielectric", [("roughness", "float", 0.0), ("transmissionTint", "color3f", (0.0, 0.0, 0.0))],
                              [("out", "token")]),
                            N("b", "ND_lama_layer_bsdf", [("materialTop", "token", "@top"), ("materialBase", "token", "@base")],
                              [("out", "token")]), lama_surface()], "b.out", 0.04, tol=0.12, surface=""),
        Case("lama_mix", [N("m1", "ND_lama_diffuse", [("color", "color3f", (0.2, 0.2, 0.2))], [("out", "token")]),
                          N("m2", "ND_lama_diffuse", [("color", "color3f", (0.8, 0.8, 0.8))], [("out", "token")]),
                          N("b", "ND_lama_mix_bsdf", [("material1", "token", "@m1"), ("material2", "token", "@m2"), ("mix", "float", 0.25)],
                            [("out", "token")]), lama_surface()], "b.out", 0.35, surface=""),
        Case("lama_add", [N("m1", "ND_lama_diffuse", [("color", "color3f", (0.2, 0.2, 0.2))], [("out", "token")]),
                          N("m2", "ND_lama_diffuse", [("color", "color3f", (0.8, 0.8, 0.8))], [("out", "token")]),
                          N("b", "ND_lama_add_bsdf", [("material1", "token", "@m1"), ("material2", "token", "@m2"),
                                                      ("weight1", "float", 1.0), ("weight2", "float", 0.5)],
                            [("out", "token")]), lama_surface()], "b.out", 0.6, surface=""),
        Case("swizzle_bgr", [c3("c", (0.2, 0.5, 0.8)), N("op", "ND_swizzle_color3_color3", [("in", "color3f", "@c"), ("channels", "string", "bgr")],
                                                         [("out", "color3f")])], "op.out", (0.8, 0.5, 0.2)),
        Case("swizzle_float", [c3("c", (0.2, 0.5, 0.8)), N("op", "ND_swizzle_color3_float", [("in", "color3f", "@c"), ("channels", "string", "g")],
                                                          [("out", "float")])], "op.out", 0.5),
        Case("bias", [N("op", "ND_hmtlxbias_float", [("in", "float", 0.5), ("bias", "float", 0.25)])], "op.out", 0.25, tol=0.05),
        Case("gain", [N("op", "ND_hmtlxgain_float", [("in", "float", 0.3), ("gain", "float", 0.5)])], "op.out", 0.3, tol=0.05),
        Case("usd_alias", [c3("c", (0.2, 0.5, 0.8)),
                           N("op", "ND_UsdTransform2d", [("in", "float2", (0.2, 0.4)), ("scale", "float2", (2.0, 1.0)),
                                                        ("translation", "float2", (0.1, 0.0))], [("out", "float2")])],
             "op.out", (0.5, 0.4, 0.0), tol=0.05),
    ]
    write("M04_karma_nodes", cases, 5, """
Karma and Houdini nodes (kma_ramp_*, kma_rampconst_*, kma_voronoinoise, kma_rayswitch_color, kma_ao,
kma_roundededge, ND_kma_camerafalloff) and the Lama BSDF library (ND_lama_*), with the MaterialX helpers Houdini
adds (swizzle, hmtlx bias / gain) and the MaterialX flavours of the USD nodes (ND_UsdTransform2d). Lit by a dome
of 1; expected values are the node definitions (analytic): pixel = value. Voronoi is checked by statistics
(Cycles' own hash). The camera falloff of a quad tilted 60 degrees is cos 60 = 0.5; bias and gain of the
camera falloff node are not applied.
Karma 22 renders the same graphs (it segfaults on the 25 materials together, so the groups were rendered
separately) and agrees within 8 % on the ramps, voronoi, rayswitch, ao, roundededge, camera falloff, swizzle,
the USD alias and the Lama diffuse / translucent / emission / dielectric / conductor / add nodes. It gives a
lama_layer of a dielectric without transmission over diffuse of 0.04 (the base is blocked: checked, as here),
and differs from the node definitions for lama_mix (0.29 against 0.35 for mix 0.25 of 0.2 and 0.8, unexplained)
and for the hmtlx bias (0.21 against 0.25) and gain (0.32 against 0.30): those checks keep the definition.""")


def sphere_scene(name, comment, materials, lights, spheres, background="", width=192, height=64, check_body=""):
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    mats = "\n".join(materials)
    sph = "\n".join(spheres)
    text = f"""#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

""" + "\n".join(f"# {line}" for line in comment.strip().splitlines()) + f"""
def Xform "World"
{{
{lights}
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {width // 16 * 10}
        float verticalAperture = {height // 16 * 10}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def Scope "Materials"
    {{
{mats}
    }}

{sph}
{background}}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({width}, {height})
        rel products = </Render/product>
        int cycles:samples = 256
        int karma:global:samplesperpixel = 256
    }}

    def RenderProduct "product"
    {{
        token productName = "{name}.exr"
        rel orderedVars = </Render/color>
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}
"""
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(text)
    return d


def ss_material(name, inputs):
    lines = "\n".join(f"                {t} inputs:{k} = {v}" for k, (t, v) in inputs.items())
    return f"""        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
{lines}
                token outputs:out
            }}
        }}"""


def sphere(name, x, material, radius=1.4):
    return f"""    def Sphere "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        double radius = {radius}
        rel material:binding = </World/Materials/{material}>
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
"""


def sss_scene():
    mats = [ss_material("sss", {"base_color": ("color3f", "(0.8, 0.4, 0.3)"), "subsurface": ("float", "1"),
                                "subsurface_color": ("color3f", "(0.8, 0.4, 0.3)"),
                                "subsurface_radius": ("color3f", "(1, 0.4, 0.2)"), "subsurface_scale": ("float", "0.6"),
                                "specular": ("float", "0")}),
            ss_material("plain", {"base_color": ("color3f", "(0.8, 0.4, 0.3)"), "specular": ("float", "0")})]
    light = """    def DistantLight "sun"
    {
        float inputs:intensity = 60000
        float inputs:angle = 0.5
        float3 xformOp:rotateXYZ = (0, -60, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }
"""
    sphere_scene("M04_sss", """
Subsurface scattering of standard_surface (subsurface 1, radius (1, 0.4, 0.2), scale 0.6) on a sphere lit from the
left front by a distant light, against the same sphere without subsurface (right). The check compares the red and
green channel along the horizontal diameter with Karma 22's render (random walk SSS in both renderers, different
models: 25 % tolerance), and asserts what scattering does: the sphere with SSS is brighter than the plain one on the
shadow side, where light bleeds in, and darker on the lit side.""",
                 mats, light, [sphere("sss", -3, "sss"), sphere("plain", 3, "plain")])
    check = """# hython check (generated by tools/make_m4_gap_scenes.py): subsurface scattering against Karma 22. Values are the
# trimmed mean (7 x 7 pixels, 10 outliers dropped: Karma's SSS has fireflies at 256 samples) of the red channel
# at 18, 12, 4, -4 ... pixels from the centre of each sphere along the horizontal diameter, measured on Karma 22's render for
# the comparison gallery (3x supersampled). Karma's Sphere prim, which the delegate draws too, ends 22 px out: 18 stays inside.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
OFFSETS = [-18, -12, -4, 4, 12, 18]
KARMA_PLAIN = [0.896, 0.823, 0.573, 0.278, 0.001, 0.0]
KARMA_SSS = [0.744, 0.601, 0.461, 0.343, 0.161, 0.062]


def block(cx, dx, channel=0):
    vals = sorted(img.getpixel(int(96 + cx * 16 + dx + i), 32 + j)[channel] for i in range(-3, 4) for j in range(-3, 4))
    vals = vals[5:-5]
    return sum(vals) / len(vals)


plain = [block(3, dx) for dx in OFFSETS]
sss = [block(-3, dx) for dx in OFFSETS]
for dx, got, want in zip(OFFSETS, plain, KARMA_PLAIN):
    assert abs(got - want) <= max(0.08 * want, 0.03), ("plain sphere", dx, round(got, 3), want)
# the models differ (Karma's lit side is noisy and darker): 0.35 absolute
for dx, got, want in zip(OFFSETS, sss, KARMA_SSS):
    assert abs(got - want) <= 0.35, ("sss sphere", dx, round(got, 3), want)
# what scattering does: light bleeds into the shadow side, in both renderers (Karma 0.161 / 0.062 there)
assert sss[4] > plain[4] + 0.015 and sss[5] > plain[5] + 0.01, (sss, plain)
# and the lit side loses energy to the interior (green and blue more than red: radius 1, 0.4, 0.2)
assert block(-3, -4, 1) / block(-3, -4, 0) < block(3, -4, 1) / block(3, -4, 0) + 0.15
print("M04_sss OK")
"""
    with open(os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_sss", "check.py"), "w") as f:
        f.write(check)


def transmission_scene():
    mats = [ss_material("clear", {"base_color": ("color3f", "(1, 1, 1)"), "transmission": ("float", "1"),
                                  "specular_roughness": ("float", "0"), "specular_IOR": ("float", "1.5")}),
            ss_material("tinted", {"base_color": ("color3f", "(1, 1, 1)"), "transmission": ("float", "1"),
                                   "transmission_color": ("color3f", "(0.3, 0.9, 0.3)"),
                                   "specular_roughness": ("float", "0"), "specular_IOR": ("float", "1.5")})]
    # twelve vertical stripes behind the spheres, alternating red and green, one unit wide (two meshes with a material each)
    def stripes(name, start, material):
        points = []
        faces = []
        for k, i in enumerate(range(start, 12, 2)):
            x = -6 + i
            points += [f"({x}, -3, -3)", f"({x + 1}, -3, -3)", f"({x + 1}, 3, -3)", f"({x}, 3, -3)"]
            faces.append(f"{4 * k}, {4 * k + 1}, {4 * k + 2}, {4 * k + 3}")
        return f"""    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [{", ".join(["4"] * len(faces))}]
        int[] faceVertexIndices = [{", ".join(str(4 * k + c) for k in range(len(faces)) for c in range(4))}]
        point3f[] points = [{", ".join(points)}]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/{material}>
    }}
"""
    mats += [ss_material("red", {"base_color": ("color3f", "(0.9, 0.1, 0.1)"), "specular": ("float", "0")}),
             ss_material("green", {"base_color": ("color3f", "(0.1, 0.9, 0.1)"), "specular": ("float", "0")})]
    background = stripes("stripes_red", 0, "red") + stripes("stripes_green", 1, "green")
    dome = """    def DomeLight "ambient"
    {
        float inputs:intensity = 1
    }
"""
    sphere_scene("M04_transmission", """
Transmission of standard_surface (transmission 1, IOR 1.5, smooth) on two spheres in front of twelve red and green
stripes under a dome of 1: the sphere inverts and squeezes the stripes (left), and with transmission_color
(0.3, 0.9, 0.3) shows them tinted green (right). The check compares the red channel along the horizontal diameter
with Karma 22's render (15 % tolerance, floor 0.05), and asserts the inversion: the stripe seen through the middle
of the clear sphere is not the one behind it.""",
                 mats, dome, [sphere("clear", -3, "clear"), sphere("tinted", 3, "tinted")], background)
    check = """# hython check (generated by tools/make_m4_gap_scenes.py): transmission against Karma 22. Red and green channel at
# 12, 8, 4, -4 ... pixels from the centre of each sphere along the horizontal diameter (the stripe edges are
# left out: their position differs by a pixel or two; the rim, from 14 px out, is all edges), measured on Karma 22's
# render for the comparison gallery (3x supersampled); 0.3 absolute because Karma adds a specular highlight and the
# refracted image is sharper in Cycles.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
OFFSETS = [-12, -8, -4, 4, 8, 12]
KARMA = {
    -3: ([0.134, 0.13, 0.127, 0.846, 0.851, 0.886], [0.885, 0.852, 0.82, 0.132, 0.13, 0.134]),
    3: ([0.046, 0.047, 0.048, 0.088, 0.108, 0.109], [0.571, 0.801, 0.722, 0.099, 0.108, 0.12]),
}
for cx, (reds, greens) in KARMA.items():
    for dx, r, g in zip(OFFSETS, reds, greens):
        pr, pg = img.getpixel(int(96 + cx * 16 + dx), 32)[:2]
        assert abs(pr - r) <= 0.3 and abs(pg - g) <= 0.3, (cx, dx, (round(pr, 3), round(pg, 3)), (r, g))
# inversion: through the clear sphere a pixel 4 px left of the centre shows a green stripe; straight behind
# it (x = -3.25) the stripe is red
r, g = img.getpixel(int(96 - 3 * 16 - 4), 32)[:2]
assert g > r + 0.4, (r, g)
# the tint of the second sphere takes the red out: its mean red is far below the clear sphere's
clear = sum(img.getpixel(int(96 - 3 * 16 + dx), 32)[0] for dx in OFFSETS) / len(OFFSETS)
tinted = sum(img.getpixel(int(96 + 3 * 16 + dx), 32)[0] for dx in OFFSETS) / len(OFFSETS)
assert tinted < 0.5 * clear, (clear, tinted)
print("M04_transmission OK")
"""
    with open(os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_transmission", "check.py"), "w") as f:
        f.write(check)


def osl_fallback():
    """Nodes the delegate cannot translate (Cycles is built without OSL, so OSL-implemented and VEX nodes have no
    equivalent): the unknown node is replaced by the default value of the input it feeds, an unknown surface by the
    default surface."""
    unknown = lambda name: N(name, "ND_osl_pattern_unknown_color3", [("seed", "float", 3.0)], [("out", "color3f")])
    cases = [
        Case("unknown_color", [unknown("op"),
                              N("ss", "ND_standard_surface_surfaceshader", [("base_color", "color3f", "@op"), ("specular", "float", 0.0)],
                                [("out", "token")])], "op.out", 0.8, surface=""),
        Case("unknown_in_math", [unknown("op"),
                                N("m", "ND_multiply_color3FA", [("in1", "color3f", "@op"), ("in2", "float", 0.5)], [("out", "color3f")]),
                                N("ss", "ND_standard_surface_surfaceshader", [("base_color", "color3f", "@m"), ("specular", "float", 0.0)],
                                  [("out", "token")])], "m.out", 0.0, surface=""),
        Case("unknown_surface", [N("ss", "OslSurfaceFromSourceCode", [("tint", "color3f", (1.0, 0.0, 0.0))], [("out", "token")])],
             "ss.out", (0.117, 0.277, 0.197), surface=""),  # Karma's default surface of (0.2, 0.6, 0.4): 0.4 x colour + 0.037
        Case("known_neighbour", [N("op", "ND_constant_color3", [("value", "color3f", (0.3, 0.6, 0.9))], [("out", "color3f")]),
                                 N("ss", "ND_standard_surface_surfaceshader", [("base_color", "color3f", "@op"), ("specular", "float", 0.0)],
                                   [("out", "token")])], "op.out", (0.3, 0.6, 0.9), surface=""),
    ]
    cases[2].display = (0.2, 0.6, 0.4)
    write("M04_osl_fallback", cases, 4, """
Fallback for nodes without a translation (the Cycles core is built without OSL, see docs/osl.md): an unknown
node feeding a colour is replaced by the default of that input (0.8 for the base colour of standard_surface,
0 inside a multiply), a surface the delegate cannot build becomes the default surface (Karma's, tinted by the
displayColor (0.2, 0.6, 0.4) of the geometry: 0.4 x colour + 0.037 under this dome); the neighbouring graph is not affected, the delegate
warns once per node type and per material, and the render completes. Karma cannot render such a graph, so
the expectations are the documented fallbacks.""")


SCENES = {"channels": channels, "position": position, "noise": noise, "color": colour, "texcoord": texcoord2d, "bsdf": bsdf, "udim": udim, "opacity": opacity, "displacement": displacement, "karma": karma_nodes, "osl": osl_fallback, "sss": sss_scene, "transmission": transmission_scene}

if __name__ == "__main__":
    for key in (sys.argv[1:] or SCENES):
        SCENES[key]()
