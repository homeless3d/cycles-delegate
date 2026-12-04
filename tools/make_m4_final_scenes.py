#!/usr/bin/env python3
"""Writes the scenes that close the last MaterialX / Karma node gaps of M4 (matrices, integer maths, arrays and curveadjust, ...).
Usage: python3 tools/make_m4_final_scenes.py [scene ...]
Each quad shows its result as a diffuse base colour under a dome of 1 (see m4_grid.py), so pixel = value; the expected values are
analytic (the MaterialX definitions, row-vector convention: out = v * M)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m4_grid import Case, N, write  # noqa: E402

V = (0.2, 0.3, 0.4)


def mul(a, b):
    n = len(a)
    return [[sum(a[i][k] * b[k][j] for k in range(n)) for j in range(n)] for i in range(n)]


def inv(a):  # Gauss-Jordan
    n = len(a)
    m = [list(map(float, r)) + [1.0 if i == j else 0.0 for j in range(n)] for i, r in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        d = m[c][c]
        m[c] = [x / d for x in m[c]]
        for r in range(n):
            if r != c:
                f = m[r][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [r[n:] for r in m]


def tr(a):
    return [list(r) for r in zip(*a)]


def det(a):
    n = len(a)
    if n == 1:
        return a[0][0]
    return sum((-1) ** j * a[0][j] * det([r[:j] + r[j + 1:] for r in a[1:]]) for j in range(n))


def vm(v, m, point=False):
    """row vector times matrix; `point` adds the last row of a 4x4"""
    out = [sum(v[i] * m[i][j] for i in range(3)) for j in range(3)]
    if point:
        out = [o + m[3][j] for j, o in enumerate(out)]
    return tuple(out)


A = [[1.0, 0.5, 0.0], [0.0, 1.0, 0.2], [0.0, 0.0, 1.0]]
B = [[0.5, 0.0, 0.0], [0.0, 2.0, 0.0], [0.1, 0.0, 1.0]]
D = [[0.3, 0.1, 0.0], [0.0, 0.4, 0.1], [0.05, 0.0, 0.2]]
C = [[2.0, 0.0, 0.0], [0.0, 0.5, 0.0], [0.1, 0.0, 0.35]]
P44 = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.1, 0.2, 0.3, 1.0]]
S44 = [[0.5, 0.0, 0.0, 0.0], [0.0, 0.6, 0.0, 0.0], [0.0, 0.0, 0.7, 0.0], [0.0, 0.0, 0.0, 1.0]]


def m3(name, m):
    return N(name, "ND_constant_matrix33", [("value", "matrix3d", tuple(tuple(r) for r in m))], [("out", "matrix3d")])


def m4(name, m):
    return N(name, "ND_constant_matrix44", [("value", "matrix4d", tuple(tuple(r) for r in m))], [("out", "matrix4d")])


def vec(name="v", value=V):
    return N(name, "ND_constant_vector3", [("value", "float3", value)], [("out", "float3")])


def apply3(name, mat="@m"):
    return N(name, "ND_transformmatrix_vector3", [("in", "float3", "@v"), ("mat", "matrix3d", mat)], [("out", "float3")])


def apply4(name, mat="@m"):
    return N(name, "ND_transformmatrix_vector3M4", [("in", "float3", "@v"), ("mat", "matrix4d", mat)], [("out", "float3")])


def two(op, ma, mb, extra=None):
    return N("m", f"ND_{op}_matrix33", [("in1", "matrix3d", "@a"), ("in2", "matrix3d", "@b")], [("out", "matrix3d")])


def scalar(name, node_id, inputs, out="float"):
    return N(name, node_id, inputs, [("out", out)])


def cases():
    out = []
    # matrix nodes with constant matrices
    out.append(Case("multiply33", [vec(), m3("a", A), m3("b", B), two("multiply", "a", "b"), apply3("op")], "op.out",
                    vm(V, mul(A, B))))
    out.append(Case("invert33", [vec(), m3("a", A), N("m", "ND_invertmatrix_matrix33", [("in", "matrix3d", "@a")], [("out", "matrix3d")]),
                                 apply3("op")], "op.out", vm(V, inv(A))))
    out.append(Case("transpose33", [vec(), m3("a", A), N("m", "ND_transpose_matrix33", [("in", "matrix3d", "@a")], [("out", "matrix3d")]),
                                    apply3("op")], "op.out", vm(V, tr(A))))
    out.append(Case("divide33", [vec(), m3("a", A), m3("b", B), two("divide", "a", "b"), apply3("op")], "op.out",
                    vm(V, mul(A, inv(B)))))
    out.append(Case("add33", [vec(), m3("a", A), m3("b", B), two("add", "a", "b"), apply3("op")], "op.out",
                    vm(V, [[A[i][j] + B[i][j] for j in range(3)] for i in range(3)])))
    out.append(Case("subtract33", [vec(), m3("a", A), m3("b", D), two("subtract", "a", "b"), apply3("op")], "op.out",
                    vm(V, [[A[i][j] - D[i][j] for j in range(3)] for i in range(3)])))
    out.append(Case("add33_float", [vec(), m3("a", A), N("m", "ND_add_matrix33FA", [("in1", "matrix3d", "@a"), ("in2", "float", 0.1)],
                                                        [("out", "matrix3d")]), apply3("op")], "op.out",
                    vm(V, [[A[i][j] + 0.1 for j in range(3)] for i in range(3)])))
    out.append(Case("create33", [vec(), N("m", "ND_creatematrix_vector3_matrix33",
                                          [("in1", "float3", tuple(A[0])), ("in2", "float3", tuple(A[1])), ("in3", "float3", tuple(A[2]))],
                                          [("out", "matrix3d")]), apply3("op")], "op.out", vm(V, A)))
    # 4x4: points get the last row (translation)
    out.append(Case("create44_vector3", [vec(), N("m", "ND_creatematrix_vector3_matrix44",
                                                  [("in1", "float3", (1.0, 0.0, 0.0)), ("in2", "float3", (0.0, 1.0, 0.0)),
                                                   ("in3", "float3", (0.0, 0.0, 1.0)), ("in4", "float3", (0.1, 0.2, 0.3))],
                                                  [("out", "matrix4d")]), apply4("op")], "op.out", vm(V, P44, True)))
    out.append(Case("multiply44", [vec(), m4("a", S44), m4("b", P44),
                                   N("m", "ND_multiply_matrix44", [("in1", "matrix4d", "@a"), ("in2", "matrix4d", "@b")], [("out", "matrix4d")]),
                                   apply4("op")], "op.out", vm(V, mul(S44, P44), True)))
    out.append(Case("invert44", [vec(), m4("a", mul(S44, P44)),
                                 N("m", "ND_invertmatrix_matrix44", [("in", "matrix4d", "@a")], [("out", "matrix4d")]), apply4("op")],
                    "op.out", vm(V, inv(mul(S44, P44)), True)))
    # chained: a matrix result is the input of another matrix node
    out.append(Case("chain", [vec(), m3("a", A), m3("b", B),
                              N("p", "ND_multiply_matrix33", [("in1", "matrix3d", "@b"), ("in2", "matrix3d", "@a")], [("out", "matrix3d")]),
                              N("m", "ND_invertmatrix_matrix33", [("in", "matrix3d", "@p")], [("out", "matrix3d")]), apply3("op")],
                    "op.out", vm(V, inv(mul(B, A)))))
    # determinant (a float)
    out.append(Case("determinant33", [m3("a", C), scalar("op", "ND_determinant_matrix33", [("in", "matrix3d", "@a")])], "op.out", det(C)))
    out.append(Case("determinant44", [m4("a", S44), scalar("op", "ND_determinant_matrix44", [("in", "matrix4d", "@a")])], "op.out", det(S44)))
    # selectors
    out.append(Case("switch33", [vec(), m3("a", A), m3("b", B), m3("c", C),
                                 N("m", "ND_switch_matrix33I", [("in1", "matrix3d", "@a"), ("in2", "matrix3d", "@b"), ("in3", "matrix3d", "@c"),
                                                                ("which", "int", 1)], [("out", "matrix3d")]), apply3("op")],
                    "op.out", vm(V, B)))
    out.append(Case("ifgreater33", [vec(), m3("a", A), m3("b", B),
                                    N("m", "ND_ifgreater_matrix33", [("value1", "float", 0.7), ("value2", "float", 0.3), ("in1", "matrix3d", "@a"),
                                                                     ("in2", "matrix3d", "@b")], [("out", "matrix3d")]), apply3("op")],
                    "op.out", vm(V, A)))
    out.append(Case("ifequal44_false", [vec(), m4("a", S44), m4("b", P44),
                                        N("m", "ND_ifequal_matrix44", [("value1", "float", 0.7), ("value2", "float", 0.3), ("in1", "matrix4d", "@a"),
                                                                       ("in2", "matrix4d", "@b")], [("out", "matrix4d")]), apply4("op")],
                    "op.out", vm(V, P44, True)))
    # the same on 4x4 and the remaining variants
    def pt(name, mnode, matrix, point=True):
        nodes = [vec(), m4("a", S44), m4("b", P44), mnode, apply4("op")] if point else None
        out.append(Case(name, nodes, "op.out", vm(V, matrix, True)))

    def two44(op, in1="@a", in2="@b", extra=()):
        return N("m", f"ND_{op}_matrix44", [("in1", "matrix4d", in1), ("in2", "matrix4d", in2)] + list(extra), [("out", "matrix4d")])

    add44 = [[S44[i][j] + P44[i][j] for j in range(4)] for i in range(4)]
    sub44 = [[P44[i][j] - S44[i][j] for j in range(4)] for i in range(4)]
    pt("add44", two44("add"), add44)
    pt("subtract44", two44("subtract", "@b", "@a"), sub44)
    pt("divide44", two44("divide", "@b", "@a"), mul(P44, inv(S44)))
    pt("transpose44", N("m", "ND_transpose_matrix44", [("in", "matrix4d", "@b")], [("out", "matrix4d")]), tr(P44))
    pt("add44_float", N("m", "ND_add_matrix44FA", [("in1", "matrix4d", "@a"), ("in2", "float", 0.1)], [("out", "matrix4d")]),
       [[S44[i][j] + 0.1 for j in range(4)] for i in range(4)])
    pt("subtract44_float", N("m", "ND_subtract_matrix44FA", [("in1", "matrix4d", "@b"), ("in2", "float", 0.1)], [("out", "matrix4d")]),
       [[P44[i][j] - 0.1 for j in range(4)] for i in range(4)])
    pt("dot44", N("m", "ND_dot_matrix44", [("in", "matrix4d", "@b")], [("out", "matrix4d")]), P44)
    pt("switch44", N("m", "ND_switch_matrix44I", [("in1", "matrix4d", "@a"), ("in2", "matrix4d", "@b"), ("which", "int", 0)], [("out", "matrix4d")]), S44)
    pt("ifgreatereq44", N("m", "ND_ifgreatereq_matrix44", [("value1", "float", 0.5), ("value2", "float", 0.5), ("in1", "matrix4d", "@b"), ("in2", "matrix4d", "@a")],
                          [("out", "matrix4d")]), P44)
    out.append(Case("create44_vector4", [vec(), N("m", "ND_creatematrix_vector4_matrix44",
                                                  [("in1", "float4", (1.0, 0.0, 0.0, 0.0)), ("in2", "float4", (0.0, 1.0, 0.0, 0.0)),
                                                   ("in3", "float4", (0.0, 0.0, 1.0, 0.0)), ("in4", "float4", (0.1, 0.2, 0.3, 1.0))],
                                                  [("out", "matrix4d")]), apply4("op")], "op.out", vm(V, P44, True)))
    out.append(Case("add33_float_sub", [vec(), m3("a", A), N("m", "ND_subtract_matrix33FA", [("in1", "matrix3d", "@a"), ("in2", "float", 0.1)],
                                                           [("out", "matrix3d")]), apply3("op")], "op.out",
                    vm(V, [[A[i][j] - 0.1 for j in range(3)] for i in range(3)])))
    out.append(Case("dot33", [vec(), m3("a", A), N("m", "ND_dot_matrix33", [("in", "matrix3d", "@a")], [("out", "matrix3d")]), apply3("op")], "op.out",
                    vm(V, A)))
    out.append(Case("ifgreatereq33", [vec(), m3("a", A), m3("b", B),
                                      N("m", "ND_ifgreatereq_matrix33", [("value1", "float", 0.2), ("value2", "float", 0.5), ("in1", "matrix3d", "@a"),
                                                                         ("in2", "matrix3d", "@b")], [("out", "matrix3d")]), apply3("op")], "op.out", vm(V, B)))
    out.append(Case("ifequal33", [vec(), m3("a", A), m3("b", B),
                                  N("m", "ND_ifequal_matrix33", [("value1", "float", 0.5), ("value2", "float", 0.5), ("in1", "matrix3d", "@a"),
                                                                 ("in2", "matrix3d", "@b")], [("out", "matrix3d")]), apply3("op")], "op.out", vm(V, A)))
    out.append(Case("switch44_two", [vec(), m4("a", S44), m4("b", P44),
                                     N("m", "ND_switch_matrix44", [("in1", "matrix4d", "@a"), ("in2", "matrix4d", "@b"), ("which", "float", 1.0)],
                                       [("out", "matrix4d")]), apply4("op")], "op.out", vm(V, P44, True)))
    out.append(Case("determinant_chain", [m3("a", A), m3("b", B),
                                          N("m", "ND_multiply_matrix33", [("in1", "matrix3d", "@a"), ("in2", "matrix3d", "@b")], [("out", "matrix3d")]),
                                          scalar("op", "ND_determinant_matrix33", [("in", "matrix3d", "@m")])], "op.out", det(mul(A, B))))
    # integer arithmetic
    out.append(Case("add_integer", [N("a", "ND_add_integer", [("in1", "int", 3), ("in2", "int", 4)], [("out", "int")]),
                                    N("c", "ND_convert_integer_float", [("in", "int", "@a")], [("out", "float")]),
                                    N("op", "ND_multiply_float", [("in1", "float", "@c"), ("in2", "float", 0.1)])], "op.out", 0.7))
    out.append(Case("subtract_integer", [N("a", "ND_subtract_integer", [("in1", "int", 10), ("in2", "int", 4)], [("out", "int")]),
                                         N("c", "ND_convert_integer_float", [("in", "int", "@a")], [("out", "float")]),
                                         N("op", "ND_multiply_float", [("in1", "float", "@c"), ("in2", "float", 0.1)])], "op.out", 0.6))
    return out


KNOTS = [(0.0, 0.0), (0.3, 0.6), (0.7, 0.7), (1.0, 1.0)]


def curve_at(x, knots=KNOTS):
    if x <= knots[0][0]:
        return knots[0][1]
    for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
        if x <= x1:
            return y0 + (x - x0) / (x1 - x0) * (y1 - y0)
    return knots[-1][1]


def curve_cases():
    out = []
    for x in (0.1, 0.2, 0.3, 0.5, 0.6, 0.7, 0.85):
        out.append(Case(f"curve_{int(x * 100)}", [N("op", "ND_curveadjust_float", [("in", "float", x), ("knots", "float2[]", KNOTS)])],
                        "op.out", curve_at(x)))
    # an array built with arrayappend; a curve whose knots are not in order and do not reach the ends
    out.append(Case("appended", [N("a", "ND_arrayappend_vector2array_vector2array", [("in1", "float2[]", KNOTS[:3]), ("in2", "float2", KNOTS[3])],
                                   [("out", "float2[]")]),
                                 N("op", "ND_curveadjust_float", [("in", "float", 0.5), ("knots", "float2[]", "@a")])], "op.out", curve_at(0.5)))
    shuffled = [(0.8, 0.4), (0.2, 0.1)]
    out.append(Case("unordered", [N("op", "ND_curveadjust_float", [("in", "float", 0.5), ("knots", "float2[]", shuffled)])], "op.out",
                    curve_at(0.5, sorted(shuffled))))
    out.append(Case("outside", [N("op", "ND_curveadjust_float", [("in", "float", 0.05), ("knots", "float2[]", shuffled)])], "op.out",
                    curve_at(0.05, sorted(shuffled))))
    out.append(Case("color3", [N("c", "ND_constant_color3", [("value", "color3f", (0.1, 0.5, 0.9))], [("out", "color3f")]),
                               N("op", "ND_curveadjust_color3", [("in", "color3f", "@c"), ("knots", "float2[]", KNOTS)], [("out", "color3f")])],
                    "op.out", tuple(curve_at(x) for x in (0.1, 0.5, 0.9))))
    out.append(Case("vector3", [N("c", "ND_constant_vector3", [("value", "float3", (0.2, 0.6, 1.0))], [("out", "float3")]),
                                N("op", "ND_curveadjust_vector3", [("in", "float3", "@c"), ("knots", "float2[]", KNOTS)], [("out", "float3")])],
                    "op.out", tuple(curve_at(x) for x in (0.2, 0.6, 1.0))))
    return out


def surface_case(name, bsdf_nodes, bsdf="d", xform="", extra="", **kw):
    """A case whose surface is ND_surface(bsdf): the base_color route of the grid cannot show a BSDF."""
    nodes = bsdf_nodes + [N("ss", "ND_surface", [("bsdf", "BSDF", f"@{bsdf}")], [("out", "surfaceshader")])]
    c = Case(name, nodes, "ss.out", surface="", xform=xform, **kw)
    c.extra = extra
    return c


def diffuse(name, color):
    return N(name, "ND_oren_nayar_diffuse_bsdf", [("color", "color3f", color), ("roughness", "float", 0.0)], [("out", "BSDF")])


def misc_cases():
    out = []
    c = Case("geomprop_integer", [N("g", "ND_geompropvalue_integer", [("geomprop", "string", "idx")], [("out", "int")]),
                                  N("c", "ND_convert_integer_float", [("in", "int", "@g")], [("out", "float")]),
                                  N("op", "ND_multiply_float", [("in1", "float", "@c"), ("in2", "float", 0.1)])], "op.out", 0.7)
    c.extra = '        int primvars:idx = 7 (\n            interpolation = "constant"\n        )\n'
    out.append(c)
    c = Case("geomprop_boolean", [N("g", "ND_geompropvalue_boolean", [("geomprop", "string", "flag")], [("out", "bool")]),
                                  N("op", "ND_convert_boolean_float", [("in", "bool", "@g")], [("out", "float")])], "op.out", 1.0, tol=0.07)
    c.extra = '        bool primvars:flag = 1 (\n            interpolation = "constant"\n        )\n'
    out.append(c)
    out.append(Case("ifgreater_boolean", [N("g", "ND_ifgreater_boolean", [("value1", "float", 0.8), ("value2", "float", 0.2), ("in1", "bool", True),
                                                                          ("in2", "bool", False)], [("out", "bool")]),
                                           N("op", "ND_convert_boolean_float", [("in", "bool", "@g")], [("out", "float")])], "op.out", 1.0, tol=0.07))
    # thin_surface: the front shades the front faces, the back the back faces
    for name, rot, want in (("thin_front", "", (0.8, 0.2, 0.2)), ("thin_back", "rotateX = 180", (0.2, 0.2, 0.8))):
        out.append(surface_case(name, [diffuse("f", (0.8, 0.2, 0.2)), diffuse("b", (0.2, 0.2, 0.8)),
                                       N("d", "ND_thin_surface", [("front_bsdf", "BSDF", "@f"), ("back_bsdf", "BSDF", "@b")],
                                         [("out", "BSDF")])],
                                bsdf="d", xform=rot, want=want, tol=0.05))
    for name, thick in (("film_off", 0.0), ("film_on", 450.0)):
        out.append(surface_case(name, [N("d", "ND_dielectric_bsdf", [("roughness", "float2", (0.05, 0.05)), ("thinfilm_thickness", "float", thick),
                                                                 ("thinfilm_ior", "float", 2.2), ("ior", "float", 1.5)], [("out", "BSDF")])],
                                bsdf="d", xform="rotateX = 50", want=None))
    return out




# ---- hex tiling -------------------------------------------------------------------------------------------------------------------

TRI_REFERENCE = r"""

def triplanar(X, Y, tex, tilt, blend, p):
    # X, Y: world offsets from the quad's centre; the quad is tilted inside its geometry: object x = X / cos t, y = Y, z = x sin t
    t = np.radians(tilt)
    x, y = X / np.cos(t), Y
    z = x * np.sin(t)
    n = np.array([-np.sin(t), 0.0, np.cos(t)])
    a = np.abs(n) / np.abs(n).sum()
    w = a ** (1.0 / max(min(blend, 1.0), 0.02))
    w = w / w.sum()
    out = 0
    for wi, (pu, pv) in zip(w, [(z, 1 - y), (x, 1 - z), (x, y)]):
        if wi > 1e-6:
            out = out + wi * hextile(pu, pv, tex, **p)
    return out
"""

HEX_DEFAULTS = dict(size=1.0, scale=1.0, rand_scale=0.0, rot=0.0, rand_rot=0.5, contrast=0.5, contrast_falloff=0.6, weightexp=7.0, seed=0)
HEX_CASES = [
    ("default", {}),
    ("rand_rot0", dict(rand_rot=0.0)),
    ("rot45", dict(rot=45.0, rand_rot=0.0)),
    ("rand_scale1", dict(rand_scale=1.0)),
    ("contrast08", dict(contrast=0.8)),
    ("falloff0", dict(contrast_falloff=0.0)),
    ("weightexp2", dict(weightexp=2.0)),
    ("seed3", dict(seed=3)),
    ("size2", dict(size=2.0)),
    ("scale2", dict(scale=2.0)),
]


def write_hex_texture(path):
    """256 x 256 grey ground with coloured discs of different sizes: a texture with structure and some brightness range."""
    import random
    from PIL import Image, ImageDraw
    rng = random.Random(7)
    img = Image.new("RGB", (256, 256))
    px = img.load()
    for y in range(256):
        for x in range(256):
            px[x, y] = (int(60 + 80 * x / 255), int(70 + 60 * y / 255), 90)
    draw = ImageDraw.Draw(img)
    for _ in range(26):
        r = rng.randint(8, 30)
        x, y = rng.randint(0, 255), rng.randint(0, 255)
        color = (rng.randint(30, 255), rng.randint(30, 255), rng.randint(30, 255))
        for dx in (-256, 0, 256):
            for dy in (-256, 0, 256):
                draw.ellipse((x - r + dx, y - r + dy, x + r + dx, y + r + dy), fill=color)
    img.save(path)



HEX_REFERENCE = r"""
import numpy as np

U = np.uint32


def rotl(x, k):
    return (x << U(k)) | (x >> U(32 - k))


def bjfinal(a, b, c):
    c = c ^ b; c = c - rotl(b, 14)
    a = a ^ c; a = a - rotl(c, 11)
    b = b ^ a; b = b - rotl(a, 25)
    c = c ^ b; c = c - rotl(b, 16)
    a = a ^ c; a = a - rotl(c, 4)
    b = b ^ a; b = b - rotl(a, 14)
    c = c ^ b; c = c - rotl(b, 24)
    return c


def hash3(x, y, z):  # MaterialX mx_hash_int(x, y, z)
    seed = U(0xdeadbeef) + U(3 << 2) + U(13)
    return bjfinal(seed + x.astype(np.int64).astype(U), seed + y.astype(np.int64).astype(U), seed + U(z))


def hash4(x, y, z, w):
    seed = U(0xdeadbeef) + U(4 << 2) + U(13)
    a = seed + x.astype(np.int64).astype(U)
    b = seed + y.astype(np.int64).astype(U)
    c = seed + U(z)
    a = a - c; a = a ^ rotl(c, 4); c = c + b
    b = b - a; b = b ^ rotl(a, 6); a = a + c
    c = c - b; c = c ^ rotl(b, 8); b = b + a
    a = a - c; a = a ^ rotl(c, 16); c = c + b
    b = b - a; b = b ^ rotl(a, 19); a = a + c
    c = c - b; c = c ^ rotl(b, 4); b = b + a
    a = a + U(w)
    return bjfinal(a, b, c)


def bits01(h):
    return h.astype(np.float32) / np.float32(0xFFFFFFFF)


def fcell(x, y, seed):
    return bits01(hash3(x, y, seed & 0x7FFFFF))


def vcell(x, y, seed):
    return [bits01(hash4(x, y, seed & 0x7FFFFF, w)) for w in range(3)]


def sample(tex, u, v):
    h, w = tex.shape[:2]
    x, y = u * w - 0.5, (1.0 - v) * h - 0.5
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    x0, y0 = x0.astype(int), y0.astype(int)
    def at(i, j):
        return tex[j % h, i % w]
    return (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy


def hextile(u, v, tex, size=1.0, scale=1.0, rand_scale=0.0, rot=0.0, rand_rot=0.5, contrast=0.5, contrast_falloff=0.6,
            weightexp=7.0, seed=0):
    pi = np.float32(np.pi)
    su, sv = u / max(size, 1e-4), v / max(size, 1e-4)
    sx, sy = su * 3.46410161513775, sv * 3.46410161513775
    skx, sky = sx, -0.57735027 * sx + 1.15470054 * sy
    bx, by = np.floor(skx), np.floor(sky)
    fx, fy = skx - bx, sky - by
    tz = 1 - fx - fy
    up = (tz <= 0).astype(np.float32)
    s2 = 2 * up - 1
    w = [-tz * s2, up - fy * s2, up - fx * s2]
    verts = [(bx + up, by + up), (bx + up, by + 1 - up), (bx + 1 - up, by + up)]
    colors, ws = [], []
    for i, (vx, vy) in enumerate(verts):
        a = np.abs(vx * vy) + np.abs(vx + vy) + pi + fcell(vx, vy, seed) * 2 * pi
        a = a - 2 * pi * np.floor(a / (2 * pi))
        a = np.where(a > pi, a - 2 * pi, a)
        angle = rot * pi / 180 + a * rand_rot
        cs, sn = np.cos(angle), np.sin(angle)
        cx, cy = vx * 0.28867513, (0.5 * vx + 0.866025403 * vy) * 0.28867513
        rs = (1 + fcell(vx, vy, seed + 1) * rand_scale) / max(scale, 1e-4)
        off = vcell(vx, vy, seed + 2)
        px, py = su - cx, sv - cy
        qx, qy = (cs * px + sn * py) * rs, (cs * py - sn * px) * rs
        c = sample(tex, qx + cx + off[0], qy + cy + off[1])
        colors.append(c)
        ws.append(w[i])
    luma = [c @ np.array([0.299, 0.587, 0.114]) for c in colors]
    wn = [(1 + (l - 1) * contrast_falloff) * np.maximum(wi, 0) ** weightexp for l, wi in zip(luma, ws)]
    tot = np.maximum(sum(wn), 1e-8)
    e = -np.log2(max(1 - contrast, 1e-4))
    g = []
    for x in (wi / tot for wi in wn):
        lo = 0.5 * np.maximum(2 * x, 0) ** e
        hi = 1 - 0.5 * np.maximum(2 - 2 * x, 0) ** e
        g.append(np.where(x > 0.4999999, hi, lo))
    gt = np.maximum(sum(g), 1e-8)
    return sum((gi / gt)[..., None] * c for gi, c in zip(g, colors))


def hextile_normal(u, v, tex, size=1.0, scale=1.0, rand_scale=0.0, rot=0.0, rand_rot=0.5, contrast=0.5, contrast_falloff=0.6,
                   weightexp=7.0, seed=0, height=0.1, invert=0):
    pi = np.float32(np.pi)
    su, sv = u / max(size, 1e-4), v / max(size, 1e-4)
    sx, sy = su * 3.46410161513775, sv * 3.46410161513775
    skx, sky = sx, -0.57735027 * sx + 1.15470054 * sy
    bx, by = np.floor(skx), np.floor(sky)
    fx, fy = skx - bx, sky - by
    tz = 1 - fx - fy
    up = (tz <= 0).astype(np.float32)
    s2 = 2 * up - 1
    w = [-tz * s2, up - fy * s2, up - fx * s2]
    verts = [(bx + up, by + up), (bx + up, by + 1 - up), (bx + 1 - up, by + up)]
    flat = np.zeros(u.shape + (3,))
    flat[..., 2] = 1.0
    ds, ws, ms = [], [], []
    for i, (vx, vy) in enumerate(verts):
        a = np.abs(vx * vy) + np.abs(vx + vy) + pi + fcell(vx, vy, seed) * 2 * pi
        a = a - 2 * pi * np.floor(a / (2 * pi))
        a = np.where(a > pi, a - 2 * pi, a)
        angle = rot * pi / 180 + a * rand_rot
        cs, sn = np.cos(angle), np.sin(angle)
        cx, cy = vx * 0.28867513, (0.5 * vx + 0.866025403 * vy) * 0.28867513
        rs = (1 + fcell(vx, vy, seed + 1) * rand_scale) / max(scale, 1e-4)
        off = vcell(vx, vy, seed + 2)
        px, py = su - cx, sv - cy
        qx, qy = (cs * px + sn * py) * rs, (cs * py - sn * px) * rs
        c = sample(tex, qx + cx + off[0], qy + cy + off[1]) * 2 - 1
        k = -1.0 if invert else 1.0
        n = np.stack([k * (cs * c[..., 0] - sn * c[..., 1]), k * (sn * c[..., 0] + cs * c[..., 1]), c[..., 2]], axis=-1)
        n = n / np.linalg.norm(n, axis=-1, keepdims=True)
        d = flat + (n - flat) * height
        dd = (d * d).sum(axis=-1)
        ds.append(d)
        ws.append(w[i])
        ms.append(np.sqrt(dd / (1 + dd)))
    wn = [(1 + (m - 1) * contrast_falloff) * np.maximum(wi, 0) ** weightexp for m, wi in zip(ms, ws)]
    tot = np.maximum(sum(wn), 1e-8)
    e = -np.log2(max(1 - contrast, 1e-4))
    g = []
    for x in (wi / tot for wi in wn):
        lo = 0.5 * np.maximum(2 * x, 0) ** e
        hi = 1 - 0.5 * np.maximum(2 - 2 * x, 0) ** e
        g.append(np.where(x > 0.4999999, hi, lo))
    gt = np.maximum(sum(g), 1e-8)
    return sum((gi / gt)[..., None] * d for gi, d in zip(g, ds))
"""


def hex_cases(node_id="kma_color_hextiling"):
    out = []
    for name, over in HEX_CASES:
        v = dict(HEX_DEFAULTS, **over)
        inputs = [("file", "asset_raw", "./tex.png"), ("sourceColorSpace", "string", "raw"),
                  ("size", "float", v["size"]), ("scale", "float", v["scale"]), ("rand_scale", "float", v["rand_scale"]),
                  ("rot", "float", v["rot"]), ("rand_rot", "float", v["rand_rot"]), ("contrast", "float", v["contrast"]),
                  ("contrast_falloff", "float", v["contrast_falloff"]), ("weightexp", "float", v["weightexp"]), ("seed", "int", v["seed"])]
        c = Case(name, [N("h", node_id, inputs, [("out", "float4"), ("weights", "float3")]),
                        N("op", "ND_convert_vector4_color3", [("in", "float4", "@h")], [("out", "color3f")])], "op.out", None)
        c.params = v
        out.append(c)
    return out



def write_normal_texture(path):
    """256 x 256 tangent-space normal map of tileable gaussian bumps (green is +v: the image rows run down)."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:256, 0:256].astype(float)
    height = np.zeros((256, 256))
    for _ in range(22):
        cx, cy, r, a = rng.uniform(0, 256), rng.uniform(0, 256), rng.uniform(10, 26), rng.uniform(-1, 1)
        for dx in (-256, 0, 256):
            for dy in (-256, 0, 256):
                height += a * np.exp(-((xx - cx - dx) ** 2 + (yy - cy - dy) ** 2) / (2 * r * r))
    gy, gx = np.gradient(height)  # rows run down: d/dv = -d/drow
    n = np.stack([-gx * 40.0, gy * 40.0, np.ones_like(height)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(path)


def hexnormal_cases():
    out = []
    for name, over in [("default", dict(height=1.0)), ("rot45", dict(rot=45.0, rand_rot=0.0, height=1.0)), ("height01", dict(height=0.1)), ("invert", dict(invert=1, height=1.0)),
                       ("contrast08", dict(contrast=0.8, height=1.0)), ("size2", dict(size=2.0, height=1.0))]:
        v = dict(HEX_DEFAULTS, **dict(dict(height=0.1, invert=0), **over))
        inputs = [("file", "asset_raw", "./tex.png"), ("sourceColorSpace", "string", "raw"), ("size", "float", v["size"]), ("scale", "float", v["scale"]),
                  ("rand_scale", "float", v["rand_scale"]), ("rot", "float", v["rot"]), ("rand_rot", "float", v["rand_rot"]),
                  ("contrast", "float", v["contrast"]), ("contrast_falloff", "float", v["contrast_falloff"]), ("weightexp", "float", v["weightexp"]),
                  ("seed", "int", v["seed"]), ("height", "float", v["height"]), ("invert", "int", v["invert"])]
        c = Case(name, [N("h", "kma_normalmap_hextiling", inputs, [("out", "float3"), ("weights", "float3")]),
                        N("m", "ND_multiply_vector3FA", [("in1", "float3", "@h"), ("in2", "float", 0.5)], [("out", "float3")]),
                        N("op", "ND_add_vector3FA", [("in1", "float3", "@m"), ("in2", "float", 0.5)], [("out", "color3f")])], "op.out", None)
        c.params = v
        out.append(c)
    return out



def tri_mesh(case, cx, cy):
    """A quad tilted inside its geometry (about the Y axis by `case.tilt` degrees), so the object-space normal is not on an axis."""
    t = math.radians(case.tilt)
    pts = [(x * math.cos(t), y, x * math.sin(t)) for x, y in ((-0.9, -0.9), (0.9, -0.9), (0.9, 0.9), (-0.9, 0.9))]
    pts = ", ".join("(%r, %r, %r)" % tuple(round(v, 6) for v in p) for p in pts)
    return (f'    def Mesh "q_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
            "        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n"
            f"        point3f[] points = [{pts}]\n"
            '        uniform token subdivisionScheme = "none"\n'
            f"        rel material:binding = </World/Materials/{case.name}>\n"
            f"        double3 xformOp:translate = ({cx}, {cy}, 0)\n"
            '        uniform token[] xformOpOrder = ["xformOp:translate"]\n    }\n')


def hextri_cases():
    out = []
    for name, tilt, blend in (("flat", 0.0, 0.02), ("tilt30", 30.0, 0.5), ("tilt60_sharp", 60.0, 0.1)):
        v = dict(HEX_DEFAULTS)
        inputs = [("file", "asset_raw", "./tex.png"), ("sourceColorSpace", "string", "raw"), ("blend", "float", blend)]
        c = Case(name, [N("h", "kma_hextiled_triplanar_color", inputs, [("out", "float4"), ("weights", "float3")]),
                        N("op", "ND_convert_vector4_color3", [("in", "float4", "@h")], [("out", "color3f")])], "op.out", None, mesh=tri_mesh)
        c.tilt, c.blend, c.params = tilt, blend, v
        out.append(c)
    return out



def mx_hash(vals):
    """MaterialX mx_hash_int (lookup3 on integers); 4 values use the mixing round first."""
    M = 0xFFFFFFFF

    def rotl(x, k):
        return ((x << k) | (x >> (32 - k))) & M

    def final(a, b, c):
        c ^= b; c = (c - rotl(b, 14)) & M
        a ^= c; a = (a - rotl(c, 11)) & M
        b ^= a; b = (b - rotl(a, 25)) & M
        c ^= b; c = (c - rotl(b, 16)) & M
        a ^= c; a = (a - rotl(c, 4)) & M
        b ^= a; b = (b - rotl(a, 14)) & M
        c ^= b; c = (c - rotl(b, 24)) & M
        return c

    n = len(vals)
    seed = (0xdeadbeef + (n << 2) + 13) & M
    v = [x & M for x in vals]
    a, b, c = seed, seed, seed
    if n == 2:
        a, b = (a + v[0]) & M, (b + v[1]) & M
    else:
        a, b, c = (a + v[0]) & M, (b + v[1]) & M, (c + v[2]) & M
    if n == 4:
        a -= c; a &= M; a ^= rotl(c, 4); c = (c + b) & M
        b -= a; b &= M; b ^= rotl(a, 6); a = (a + c) & M
        c -= b; c &= M; c ^= rotl(b, 8); b = (b + a) & M
        a -= c; a &= M; a ^= rotl(c, 16); c = (c + b) & M
        b -= a; b &= M; b ^= rotl(a, 19); a = (a + c) & M
        c -= b; c &= M; c ^= rotl(b, 4); b = (b + a) & M
        a = (a + v[3]) & M
    return final(a, b, c)


def cell_cases():
    out = []
    for i, p in enumerate(((0.5, 0.5, 0.5), (3.2, -1.7, 5.5), (-0.3, 0.1, 100.9), (12.0, 7.0, -4.0))):
        want = mx_hash([math.floor(x) for x in p]) / 4294967295.0
        out.append(Case(f"cell3d_{i}", [N("op", "ND_cellnoise3d_float", [("position", "float3", p)])], "op.out", want, tol=0.02))
    for i, p in enumerate(((0.5, 0.5), (3.2, -1.7), (-0.3, 8.9))):
        want = mx_hash([math.floor(x) for x in p]) / 4294967295.0
        out.append(Case(f"cell2d_{i}", [N("op", "ND_cellnoise2d_float", [("texcoord", "float2", p)])], "op.out", want, tol=0.02))
    return out



def kma_cases():
    out = []

    def rot(name, amount, want, tangent=None):
        inputs = [("amount", "float", amount)]
        if tangent:  # authored: Karma ignores it and takes the surface's tangent and normal
            inputs += [("tangent", "float3", tangent), ("axis", "float3", (0.0, 0.0, 1.0))]
        out.append(Case(name, [N("op", "kma_tangentrotate", inputs, [("out", "float3")])], "op.out", want, tol=0.04))

    r = math.sqrt(0.5)
    rot("tangentrotate_0", 0.0, (1.0, 0.0, 0.0))            # the quad's tangent is +x and its normal +z
    rot("tangentrotate_quarter", -0.25, (0.0, 1.0, 0.0))    # in turns, clockwise about the normal
    rot("tangentrotate_eighth", -0.125, (r, r, 0.0))
    rot("tangentrotate_turn", 1.0, (1.0, 0.0, 0.0))
    rot("tangentrotate_authored", 0.25, (1.0, 0.0, 0.0), tangent=(0.0, 1.0, 0.0))  # Cycles only
    out.append(Case("rayimport_level", [N("op", "kma_rayimport_float", [("name", "string", "ray:level"), ("in", "float", 0.3)], [("out", "float")])],
                    "op.out", 0.0, tol=0.04))  # the camera ray: level 0
    out.append(Case("rayimport_other_name", [N("op", "kma_rayimport_float", [("name", "string", "foo"), ("in", "float", 0.3)], [("out", "float")])],
                    "op.out", 0.3, tol=0.04))
    out.append(Case("rayimport_vec3", [N("op", "kma_rayimport_vec3", [("name", "string", "foo"), ("in", "float3", (0.2, 0.4, 0.6))], [("out", "float3")])],
                    "op.out", (0.2, 0.4, 0.6), tol=0.04))
    out.append(Case("rayimport_shadow_int", [N("op", "kma_rayimport_int", [("name", "string", "ray:isshadowray"), ("in", "int", 5)], [("out", "int")]),
                                              N("c", "ND_convert_integer_float", [("in", "int", "@op")], [("out", "float")])], "c.out", 0.0, tol=0.04))
    out.append(Case("rayimport_int_value", [N("op", "kma_rayimport_int", [("name", "string", "foo"), ("in", "int", 5)], [("out", "int")]),
                                             N("c", "ND_convert_integer_float", [("in", "int", "@op")], [("out", "float")]),
                                             N("m", "ND_multiply_float", [("in1", "float", "@c"), ("in2", "float", 0.1)])], "m.out", 0.5, tol=0.04))
    return out


SCENES = {
    "M04_mtlx_matrix": (cases, 7, """
MaterialX matrix nodes (matrix33 / matrix44): constants, creatematrix, add, subtract, multiply, divide, transpose,
invertmatrix, determinant, switch / ifgreater / ifequal and chains of them, read by transformmatrix (row vectors: v * M; a
point also gets the last row of a 4x4), plus integer add and subtract. Cycles has no matrix sockets: the delegate evaluates
the matrix nodes of constants on the host (material.cpp matrixNode). The expected values are analytic."""),
    "M04_mtlx_curveadjust": (curve_cases, 5, """
ND_curveadjust (float, colour3 and vector3: the same curve on every channel) with knots from a vector2 array, also one built by
ND_arrayappend. The definition is a deprecated proposal (MaterialX 1.39.2 rolled it back): Houdini's MDL library returns the input
and Karma 21 renders it black, so no generator gives a reference. The delegate takes the curve as linear between the knots (sorted by
x) and constant outside them; the expected values are that piecewise-linear curve."""),
    "M04_karma_hextiling": (hex_cases, 5, """
kma_color_hextiling: an image read through Mikkelsen's hex tiling, the three tiles around a point each with a random rotation, scale and
offset from MaterialX's cell noise (core patch 0024), blended by weights that follow the tile and the brightness. The check recomputes
the algorithm in Python (numpy) and compares it with the render; Karma 21 is compared with the same numbers in docs/mtlx_coverage.md."""),
    "M04_karma_hextiling_normal": (hexnormal_cases, 3, """
kma_normalmap_hextiling on a flat quad (the tangent space is the quad's): each tile's normal, turned back by the tile's rotation, lerped from
the surface normal by `height`, blended like the colour version. Shown as n * 0.5 + 0.5. The check recomputes it in Python."""),
    "M04_karma_hextiling_triplanar": (hextri_cases, 3, """
kma_hextiled_triplanar_color on a quad tilted in its own geometry (0, 30 and 60 degrees about Y): the image hex-tiled on the planes of the object
(X: (z, 1 - y), Z: (x, y)), blended by the object-space normal's components raised to 1 / blend. The check recomputes it in Python; the tilted
quads agree with it to 0.07 (tolerance 0.08) and Karma 21 differs from the same reference by 0.08 and from Cycles by 0.046, as much as on a flat quad (0.04): the
remaining difference is the two renderers' filtering of a compressed texture."""),
    "M04_mtlx_cellnoise": (cell_cases, 4, """
ND_cellnoise2d / ND_cellnoise3d at constant positions: the value is MaterialX's mx_hash_int of the integer cell (Jenkins lookup3) over 2^32 - 1,
computed here in Python. Cycles' own white noise hashes the bits of the float coordinates and gave other numbers (core patch 0024,
White Noise MX2D / MX3D, makes it the integer hash)."""),
    "M04_karma_nodes_final": (kma_cases, 3, """
kma_tangentrotate (`amount` in turns, clockwise about the axis, on the surface's own tangent and normal: Karma 21 takes (1, 0, 0) about +z by 0.25 to (0, -1, 0); it ignores an authored tangent and axis, Cycles uses them, `tangentrotate_authored`) and kma_rayimport_*
(ray:level and ray:isshadowray read the camera ray: 0; any other name gives `in`). The values are Karma 21's, which Cycles matches."""),
    "M04_mtlx_misc": (misc_cases, 4, """
ND_geompropvalue integer and boolean (primvars read as numbers), ND_thin_surface (front and back faces)."""),
}


def compare(name, image):
    """Prints what an image (Karma's, say) has at the centre of each quad next to the expected value. Run it with hython."""
    import OpenImageIO as oiio
    from m4_grid import positions
    build, cols, _ = SCENES[name]
    cs = build()
    img = oiio.ImageBuf(image)
    for c, (_, _, x, y) in zip(cs, positions(cs, cols)[1]):
        px = img.getpixel(int(x), int(y))[:3]
        want = c.want if isinstance(c.want, (tuple, list)) else (c.want,) * 3
        if c.want is None:
            continue
        worst = max(abs(a - b) for a, b in zip(px, want))
        print(f"{c.name:20s} got {tuple(round(v, 3) for v in px)} want {tuple(round(v, 3) for v in want)} max diff {worst:.3f}")


def write_hex(name):
    import m4_grid
    m4_grid.PX, m4_grid.CELL = 64, 128  # bigger quads: the texture needs the pixels
    normal = name.endswith("_normal")
    tri = name.endswith("_triplanar")
    cs = (hexnormal_cases if normal else hextri_cases if tri else hex_cases)()
    cols = SCENES[name][1]
    write(name, cs, cols, SCENES[name][2])
    d = os.path.join(m4_grid.ROOT, "tests", "scenes", name)
    (write_normal_texture if normal else write_hex_texture)(os.path.join(d, "tex.png"))
    rows, pos = m4_grid.positions(cs, cols)
    lines = ["# hython check (generated by tools/make_m4_final_scenes.py)"] + ["# " + x for x in SCENES[name][2].strip().splitlines()]
    lines += ["import os", "import sys", "import OpenImageIO as oiio", HEX_REFERENCE + (TRI_REFERENCE if tri else ""), "",
              "tex = np.array(oiio.ImageBuf(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tex.png')).get_pixels(oiio.FLOAT))[..., :3]",
              "img = oiio.ImageBuf(sys.argv[1])",
              "pix = np.array(img.get_pixels(oiio.FLOAT))[..., :3]",
              f"assert pix.shape[:2] == ({128 * rows}, {128 * cols}), pix.shape",
              "MEAN_TOL, P95_TOL = %s" % ("0.08, 0.28" if tri else "0.02, 0.06" if not normal else "0.015, 0.05"),
              "CASES = %r" % [(c.name, c.params, x - 64, y - 64) + ((c.tilt, c.blend) if tri else ()) for c, (_, _, x, y) in zip(cs, pos)],
              "bad = []",
              "for name, p, x0, y0, *extra in CASES:",
              "    tilt, blend = extra if extra else (0, 0)",
              ] + ([
              "    xs, ys = np.meshgrid(np.arange(8, 120), np.arange(8, 120))",
              "    X, Y = (xs + 0.5 - 64) / 64.0, -(ys + 0.5 - 64) / 64.0",
              "    ok = (np.abs(X) < 0.9 * np.cos(np.radians(tilt)) - 0.06) & (np.abs(Y) < 0.84)",
              "    want = triplanar(X, Y, tex, tilt, blend, p)",
              "    got = pix[y0 + 8:y0 + 120, x0 + 8:x0 + 120]",
              "    err = np.abs(got - want).mean(axis=2)[ok]",
              ] if tri else [
              "    # the quad covers 115.2 of the 128 pixels of its cell; keep clear of its edge",
              "    xs, ys = np.meshgrid(np.arange(12, 116), np.arange(12, 116))",
              "    u = (xs + 0.5 - 6.4) / 115.2",
              "    v = 1.0 - (ys + 0.5 - 6.4) / 115.2",
              "    want = %s" % ("hextile_normal(u, v, tex, **p) * 0.5 + 0.5" if normal else "hextile(u, v, tex, **p)"),
              "    got = pix[y0 + 12:y0 + 116, x0 + 12:x0 + 116]",
              "    err = np.abs(got - want).mean(axis=2)",
              ]) + [
              "    print('%-12s mean error %.4f, 95th percentile %.4f' % (name, err.mean(), np.percentile(err, 95)))",
              ] + (["    if p['height'] > 0.5 and got.std(axis=(0, 1)).max() < 0.03:", "        bad.append(name + ' flat')"] if normal else []) + [
              "    if err.mean() >= MEAN_TOL or np.percentile(err, 95) >= P95_TOL:",
              "        bad.append(name)",
              "assert not bad, bad",
              "print('%s OK')" % name]
    with open(os.path.join(d, "check.py"), "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--compare":
        return compare(sys.argv[2], sys.argv[3])
    names = sys.argv[1:] or list(SCENES)
    for name in names:
        if name.startswith("M04_karma_hextiling"):
            write_hex(name)
            print("wrote", name)
            continue
        build, cols, comment = SCENES[name]
        cs = build()
        tail = ""
        if name == "M04_mtlx_misc":
            import m4_grid
            pos = {c.name: (x, y) for c, (_, _, x, y) in zip(cs, m4_grid.positions(cs, cols)[1])}
            tail = ("off, on = px(%d, %d), px(%d, %d)\n"
                    "assert max(off) - min(off) < 0.004, ('film off must stay grey', off)\n"
                    "assert max(abs(a - b) for a, b in zip(off, on)) > 0.01 and max(on) - min(on) > 0.01, ('thin film must change and colour the reflection', off, on)\n"
                    % (pos["film_off"] + pos["film_on"]))
        write(name, cs, cols, comment, tail=tail)
        print("wrote", name)


if __name__ == "__main__":
    main()
