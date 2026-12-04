#!/usr/bin/env python3
"""Writes M04_mtlx_graphs: MaterialX definitions that are node graphs in Houdini's MaterialX libraries (circle, line,
trianglewave, grid, hexagon, tiled patterns, colour space transforms, colorcorrect, randomfloat, unifiednoise ...) and that
the delegate expands (src/delegate/mtlxGraph.cpp, GraphBuilder::expandNodeGraph), plus matrix transforms and the
compositing nodes. Expected values are the definitions evaluated by hand (see the formulas below); the Perlin noise of
unifiednoise3d is checked against a Python port of MaterialX's noise (tools/data/mxnoise_ref.py).
Usage: python3 tools/make_m4_graph_scenes.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m4_grid import Case, N, write  # noqa: E402

C3 = (0.3, 0.5, 0.7)

# row-major strings of the MaterialX cmlib matrices, acting on row vectors (out_j = sum_i v_i * M[i][j])
ACES = [1.705050992658, -0.130256417507, -0.024003356805, -0.621792120657, 1.140804736575, -0.128968976065,
        -0.083258872001, -0.010548319068, 1.15297233287]
P3 = [1.22493029, -0.04205868, -0.01964128, -0.22492968, 1.04205894, -0.07864794, 0.00000006, -0.00000001, 1.09828925]
ADOBE = [1.39835574, -2.50233861e-16, 2.77555756e-17, -0.398355744, 1.0, -0.0429289893, 0.0, 0.0, 1.04292899]


def op(name, node_id, inputs, outputs=(("out", "float"),)):
    return N(name, node_id, inputs, outputs)


def const3(name="c", value=C3):
    return N(name, "ND_constant_color3", [("value", "color3f", value)], [("out", "color3f")])


def mat_apply(m, v):
    return tuple(sum(v[i] * m[i * 3 + j] for i in range(3)) for j in range(3))


def srgb(x):
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def uv_ramp(name, hi):
    """float 0..hi along u (ND_ramplr_float on the default UV map)"""
    return op(name, "ND_ramplr_float", [("valuel", "float", 0.0), ("valuer", "float", hi)])


def graphs():
    cases = []
    # --- patterns (analytic) ---
    cases.append(Case("circle", [op("op", "ND_circle_float", [("center", "float2", (0.5, 0.5)), ("radius", "float", 0.3)])],
                      "op.out", None,
                      samples=[(dx, dy, "1.0 if (u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.09 else 0.0")
                               for dx, dy in ((0, 0), (5, 5), (10, 0), (-12, -12), (0, 12))]))
    cases.append(Case("line", [op("op", "ND_line_float", [("radius", "float", 0.1), ("point1", "float2", (0.25, 0.25)),
                                                         ("point2", "float2", (0.75, 0.75))])],
                      "op.out", None,
                      samples=[(0, 0, "1.0"), (3, -3, "1.0"), (-9, -9, "0.0"), (9, 9, "0.0"), (12, -12, "0.0")]))
    cases.append(Case("trianglewave", [uv_ramp("r", 3.0), op("op", "ND_trianglewave_float", [("in", "float", "@r")])],
                      "op.out", None,
                      samples=[(dx, 0, "0.5 - abs((3.0 * u) % 1.0 - 0.5)") for dx in (-8, -3, 3, 7)], tol=0.1))
    # patterns whose formula is long: coverage statistics (values 0/1)
    cases.append(Case("grid", [op("op", "ND_grid_color3", [("uvtiling", "float2", (4.0, 4.0)), ("thickness", "float", 0.1)],
                                  [("out", "color3f")])], "op.out", None,
                      stats={"mean": [(0.05, 0.95)] * 3, "min": [(0.0, 0.2)] * 3, "max": [(0.5, 1.01)] * 3}))
    cases.append(Case("hexagon", [op("op", "ND_hexagon_float", [("center", "float2", (0.5, 0.5)), ("radius", "float", 0.35)])],
                      "op.out", None,
                      samples=[(0, 0, "1.0"), (-12, 12, "0.0"), (12, -12, "0.0")]))
    cases.append(Case("tiledcircles", [op("op", "ND_tiledcircles_color3", [("uvtiling", "float2", (3.0, 3.0)),
                                                                           ("size", "float", 0.6)], [("out", "color3f")])],
                      "op.out", None,
                      stats={"mean": [(0.1, 0.7)] * 3, "min": [(0.0, 0.01)] * 3, "max": [(0.99, 1.01)] * 3}))
    cases.append(Case("hmtlxcheckers2d", [op("op", "ND_hmtlxcheckers2d_float", [("freq", "float2", (4.0, 4.0))])],
                      "op.out", None,
                      stats={"mean": [(0.3, 0.7)] * 3, "min": [(0.0, 0.01)] * 3, "max": [(0.99, 1.01)] * 3}))
    # --- colour space transforms (matrices of the cmlib, row vectors) ---
    cases.append(Case("acescg", [const3(), op("op", "ND_acescg_to_lin_rec709_color3", [("in", "color3f", "@c")],
                                              [("out", "color3f")])], "op.out", mat_apply(ACES, C3)))
    cases.append(Case("lin_displayp3", [const3(), op("op", "ND_lin_displayp3_to_lin_rec709_color3", [("in", "color3f", "@c")],
                                                     [("out", "color3f")])], "op.out", mat_apply(P3, C3)))
    cases.append(Case("srgb_displayp3", [const3(), op("op", "ND_srgb_displayp3_to_lin_rec709_color3",
                                                      [("in", "color3f", "@c")], [("out", "color3f")])], "op.out",
                      mat_apply(P3, tuple(srgb(x) for x in C3))))
    cases.append(Case("adobergb", [const3(), op("op", "ND_adobergb_to_lin_rec709_color3", [("in", "color3f", "@c")],
                                                [("out", "color3f")])], "op.out",
                      mat_apply(ADOBE, tuple(x ** (563 / 256) for x in C3))))
    cases.append(Case("transformmatrix", [const3(value=C3),
                                          op("op", "ND_transformmatrix_vector3", [("in", "float3", "@c"),
                                                                                   ("mat", "matrix3d", ((0.0, 1.0, 0.0), (0.5, 0.0, 0.0), (0.0, 0.0, 2.0)))],
                                             [("out", "float3")])], "op.out", (0.25, 0.3, 1.4)))
    # --- colour correction ---
    cases.append(Case("colorcorrect_exposure", [const3(), op("op", "ND_colorcorrect_color3", [("in", "color3f", "@c"),
                                                                                              ("exposure", "float", 1.0)],
                                                             [("out", "color3f")])], "op.out",
                      tuple(2 * x for x in C3), tol=0.05))
    # --- compositing without alpha ---
    cases.append(Case("minus", [const3("fg", (0.1, 0.2, 0.3)), const3("bg", (0.5, 0.6, 0.7)),
                                op("op", "ND_minus_color3", [("fg", "color3f", "@fg"), ("bg", "color3f", "@bg"), ("mix", "float", 1.0)],
                                   [("out", "color3f")])], "op.out", (0.4, 0.4, 0.4)))
    cases.append(Case("inside", [const3("c"), op("op", "ND_inside_color3", [("in", "color3f", "@c"), ("mask", "float", 0.5)],
                                                 [("out", "color3f")])], "op.out", tuple(0.5 * x for x in C3)))
    cases.append(Case("outside", [const3("c"), op("op", "ND_outside_color3", [("in", "color3f", "@c"), ("mask", "float", 0.25)],
                                                  [("out", "color3f")])], "op.out", tuple(0.75 * x for x in C3)))
    # --- random ---
    cases.append(Case("randomfloat", [op("op", "ND_randomfloat_float", [("in", "float", 3.0), ("min", "float", 0.25), ("max", "float", 0.75), ("seed", "int", 7)])],
                      "op.out", None, stats={"mean": [(0.25, 0.75)] * 3, "std": [(0.0, 0.01)] * 3}))
    # --- unified noise: type 0 is the Perlin noise3d on the scaled object position (as M04_mtlx_noise) ---
    cases.append(Case("unifiednoise3d", [
        op("p", "ND_position_vector3", [("space", "string", "object")], [("out", "float3")]),
        op("s", "ND_multiply_vector3FA", [("in1", "float3", "@p"), ("in2", "float", 8.0)], [("out", "float3")]),
        op("op", "ND_unifiednoise3d_float", [("position", "float3", "@s"), ("type", "int", 0)])],
        "op.out", None,
        samples=[(dx, dy, "min(max(perlin3((u - 0.5) * 1.8 * 8, (v - 0.5) * 1.8 * 8, 0.0) * 0.5 + 0.5, 0.0), 1.0)")
                 for dx, dy in ((-9, -9), (-3, 4), (4, -5), (9, 9), (0, 0))], tol=0.1))
    # --- the colour4 version of a colour space transform: a graph that combines (colour, alpha) with combine2_color4CF ---
    cases.append(Case("srgb_displayp3_color4", [op("op", "ND_srgb_displayp3_to_lin_rec709_color4",
                                                   [("in", "float4", C3 + (0.5,))], [("out", "float4")])], "op.out",
                      mat_apply(P3, tuple(srgb(x) for x in C3))))
    return cases


HELPERS_FILE = os.path.join(os.path.dirname(__file__), "data", "mxnoise_ref.py")


def main():
    helpers = "# MaterialX Perlin noise (tools/data/mxnoise_ref.py)\n" + open(HELPERS_FILE).read() + "\n\n"
    write("M04_mtlx_graphs", graphs(), 4, """
MaterialX definitions implemented as node graphs (circle, line, trianglewave, grid, hexagon, tiledcircles, checkers,
colour space transforms, colorcorrect, minus/inside/outside, randomfloat, unifiednoise3d) and matrix transforms. The
delegate expands the graph from Houdini's MaterialX libraries. Analytic values from the definitions; long formulas
(grid, tiled patterns) are checked by their value range. unifiednoise3d type 0 is checked pixel by pixel against a port
of MaterialX's Perlin noise.""", helpers=helpers)


if __name__ == "__main__":
    main()
