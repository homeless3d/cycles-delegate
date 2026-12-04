"""Builds M04 test scenes: a grid of quads, each shown through a small MaterialX graph.

Every quad is lit by a dome light of 1 and shaded with a standard_surface (specular 0) whose base_color
is the output under test, so the pixel equals the value (diffuse white furnace). check.py files are
generated with the expected values; they use the pixel at the quad centre, or several offsets, or
statistics over the quad.

A case is `Case(name, nodes, use, want, ...)`:
  nodes   list of N(name, node_id, inputs, outputs); inputs is [(name, usd_type, value)], a value
          "@node.out" connects to another node of the case
  use     "node.output" of the shader that feeds base_color
  want    (r, g, b) tuple, a float (grey) or None when `stats` / `samples` are given
  stats   dict of conditions on the region of the quad: mean, min, max, std, each (lo, hi) (per channel
          list or a (lo, hi) pair applying to the red channel), and "equal" = fraction of horizontal
          neighbours with the same value
  samples list of (dx, dy, expr) with the offset in pixels from the centre and the expected value as a
          Python expression of u, v (the uv at that pixel, st spans 0..1 over the quad)
"""
import os

ROOT = os.environ.get("M4_GRID_ROOT") or os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
PX = 16  # pixels per unit
CELL = 32  # pixels per quad cell (2 units)


class N:
    def __init__(self, name, node_id, inputs=(), outputs=(("out", "float"),)):
        self.name, self.id, self.inputs, self.outputs = name, node_id, list(inputs), list(outputs)


class Case:
    def __init__(self, name, nodes, use, want=None, tol=0.03, stats=None, samples=None, xform="", st=True,
                 surface=None, mesh=None, rendersize=None):
        self.name, self.nodes, self.use, self.want, self.tol = name, nodes, use, want, tol
        self.stats, self.samples, self.xform, self.st = stats, samples, xform, st
        self.surface, self.mesh = surface, mesh


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return repr(round(v, 6))
    if isinstance(v, (tuple, list)):
        return "(" + ", ".join(fmt(x) for x in v) + ")"
    return str(v)


def usd_value(t, v):
    if t.endswith("[]"):
        quote = t.startswith("string") or t.startswith("token")
        return "[" + ", ".join(f'"{x}"' if quote else fmt(x) for x in v) + "]"
    if t in ("string", "token") or t == "asset":
        return f'"{v}"' if t != "asset" else f"@{v}@"
    return fmt(v)


def node_text(case, base, node):
    L = [f'            def Shader "{node.name}"', "            {"]
    L += [f"                {line}" for line in getattr(node, "info", [f'uniform token info:id = "{node.id}"'])]
    for name, t, v in node.inputs:
        if isinstance(v, str) and v.startswith("@"):
            src, out = (v[1:].split(".") + ["out"])[:2]
            L.append(f"                {t} inputs:{name}.connect = </World/Materials/{case.name}/{src}.outputs:{out}>")
        elif t == "asset_raw":  # an image read as data; Houdini 21 takes it from a sourceColorSpace input, Houdini 22 from this metadata
            L.append(f'                asset inputs:{name} = @{v}@ (colorSpace = "raw")')
        else:
            L.append(f"                {t} inputs:{name} = {usd_value(t, v)}")
    for name, t in node.outputs:
        L.append(f"                {t} outputs:{name}")
    L.append("            }")
    return "\n".join(L)


def material_text(case):
    surface = case.surface
    if surface is None:
        src, out = case.use.split(".")
        surface = (
            '            def Shader "ss"\n            {\n'
            '                uniform token info:id = "ND_standard_surface_surfaceshader"\n'
            f"                color3f inputs:base_color.connect = </World/Materials/{case.name}/{src}.outputs:{out}>\n"
            "                float inputs:specular = 0\n                token outputs:out\n            }"
        )
    if surface == "":  # the nodes of the case include the node called "ss" feeding the surface terminal
        surface = None
        raw = True
    else:
        raw = False
    L = [f'        def Material "{case.name}"', "        {",
         f"            token {getattr(case, 'terminal', 'outputs:mtlx:surface')}.connect = </World/Materials/{case.name}/ss.outputs:{getattr(case, 'terminal_output', 'out')}>"]
    if not raw:
        L.append(surface)
    for n in case.nodes:
        L.append(node_text(case, case.name, n))
    L.append("        }")
    return "\n".join(L)


def mesh_text(case, cx, cy):
    if case.mesh:
        return case.mesh(case, cx, cy)
    st = ""
    if case.st:
        st = ('        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (\n'
              '            interpolation = "vertex"\n        )\n')
    xform = case.xform or ""
    st += getattr(case, "extra", "")  # more primvars, written as indented USD lines
    if getattr(case, "display", None):
        st += ('        color3f[] primvars:displayColor = [' + fmt(case.display) +
               '] (\n            interpolation = "constant"\n        )\n')
    ops = ['xformOp:translate'] + (['xformOp:rotateX'] if "rotateX" in xform else [])
    extra = ""
    if "rotateX" in xform:
        extra = "        float xformOp:rotateX = " + xform.split("=")[1].strip() + "\n"
    return (f'    def Mesh "q_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
            "        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n"
            "        point3f[] points = [(-0.9, -0.9, 0), (0.9, -0.9, 0), (0.9, 0.9, 0), (-0.9, 0.9, 0)]\n"
            '        uniform token subdivisionScheme = "none"\n'
            f"{st}        rel material:binding = </World/Materials/{case.name}>\n"
            f"        double3 xformOp:translate = ({cx}, {cy}, 0)\n{extra}"
            f"        uniform token[] xformOpOrder = [{', '.join(chr(34) + o + chr(34) for o in ops)}]\n    }}\n")


def positions(cases, cols):
    rows = (len(cases) + cols - 1) // cols
    out = []
    for i, c in enumerate(cases):
        cx = -(cols - 1) + 2 * (i % cols)
        cy = (rows - 1) - 2 * (i // cols)
        out.append((cx, cy, CELL * cols // 2 + cx * PX, CELL * rows // 2 - cy * PX))
    return rows, out


def scene_text(name, cases, cols, comment, extra_prims="", settings=""):
    rows, pos = positions(cases, cols)
    w, h = CELL * cols, CELL * rows
    L = ["#usda 1.0", "(", '    defaultPrim = "World"', "    metersPerUnit = 1", '    upAxis = "Y"',
         '    renderSettingsPrimPath = "/Render/settings"', ")", ""]
    L += [f"# {line}" for line in comment.strip().splitlines()]
    L += ['def Xform "World"', "{", '    def DomeLight "ambient"', "    {", "        float inputs:intensity = 1",
          "    }", "", '    def Camera "cam"', "    {", '        token projection = "orthographic"',
          f"        float horizontalAperture = {cols * 20}", f"        float verticalAperture = {rows * 20}",
          "        float focalLength = 50", "        double3 xformOp:translate = (0, 0, 20)",
          '        uniform token[] xformOpOrder = ["xformOp:translate"]', "    }", "",
          '    def Scope "Materials"', "    {"]
    for c in cases:
        L.append(material_text(c))
    L.append("    }")
    L.append("")
    for c, (cx, cy, _, _) in zip(cases, pos):
        L.append(mesh_text(c, cx, cy))
    L.append(extra_prims)
    L += ["}", "", 'def Scope "Render"', "{", '    def RenderSettings "settings"', "    {",
          "        rel camera = </World/cam>", f"        int2 resolution = ({w}, {h})",
          "        rel products = </Render/product>"] + ([f"        {settings}"] if settings else []) + [
          "    }", "", '    def RenderProduct "product"', "    {",
          f'        token productName = "{name}.exr"', "        rel orderedVars = </Render/color>", "    }", "",
          '    def RenderVar "color"', "    {", '        uniform token dataType = "color4f"',
          '        uniform string sourceName = "color"', '        uniform token sourceType = "raw"',
          '        string driver:parameters:aov:husk:name = "color"', "    }", "}", ""]
    return "\n".join(L)


CHECK_HEAD = '''import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
W, H = img.spec().width, img.spec().height
assert (W, H) == (%(w)d, %(h)d), (W, H)


def px(x, y):
    return img.getpixel(int(x), int(y))[:3]


def region(cx, cy, half=10):
    return [[px(cx + dx, cy + dy) for dx in range(-half, half)] for dy in range(-half, half)]


def stats(cx, cy):
    pix = [p for row in region(cx, cy) for p in row]
    n = len(pix)
    mean = [sum(p[c] for p in pix) / n for c in range(3)]
    std = [(sum((p[c] - mean[c]) ** 2 for p in pix) / n) ** 0.5 for c in range(3)]
    low = [min(p[c] for p in pix) for c in range(3)]
    high = [max(p[c] for p in pix) for c in range(3)]
    same = [sum(1 for p, q in zip(row, row[1:]) if max(abs(p[c] - q[c]) for c in range(3)) < 1e-4)
            / (len(row) - 1) for row in region(cx, cy)]
    return {"mean": mean, "std": std, "min": low, "max": high, "equal": [sum(same) / len(same)] * 3}


def near(got, want, tol, label):
    want = (want,) * 3 if not isinstance(want, (tuple, list)) else want
    assert all(abs(g - w) <= max(tol * abs(w), 0.012) for g, w in zip(got, want)), \\
        f"{label}: got {tuple(round(g, 4) for g in got)}, expected {tuple(round(w, 4) for w in want)}"


'''


def check_text(name, cases, cols, comment, tail="", helpers=""):
    rows, pos = positions(cases, cols)
    L = ["# hython check (generated by tools/make_m4_gap_scenes.py)"] + [f"# {x}" for x in comment.strip().splitlines()]
    L.append(CHECK_HEAD % {"w": CELL * cols, "h": CELL * rows})
    L.append(helpers)
    for c, (_, _, x, y) in zip(cases, pos):
        if c.want is not None:
            w = c.want
            L.append(f"near(px({x}, {y}), {w!r}, {c.tol}, {c.name!r})")
        for dx, dy, expr in (c.samples or []):
            u = f"(0.5 + ({dx} + 0.5) / 28.8)"
            v = f"(0.5 - ({dy} + 0.5) / 28.8)"
            L.append(f"u, v = {u}, {v}")
            L.append(f"near(px({x} + {dx}, {y} + {dy}), {expr}, {c.tol}, {c.name!r} + ' at ({dx},{dy})')")
        if c.stats:
            L.append(f"s = stats({x}, {y})")
            for key, cond in c.stats.items():
                if isinstance(cond, list):
                    pairs = cond
                else:
                    pairs = [cond, None, None]
                for ch, pair in enumerate(pairs):
                    if pair is None:
                        continue
                    lo, hi = pair
                    L.append(f"assert {lo} <= s[{key!r}][{ch}] <= {hi}, "
                             f"({c.name!r}, {key!r}, {ch}, s[{key!r}][{ch}])")
    L.append(tail)
    L.append(f'print("{name} OK")')
    return "\n".join(L) + "\n"


def write(name, cases, cols, comment, extra_prims="", helpers="", settings="", tail=""):
    d = os.path.join(ROOT, "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(scene_text(name, cases, cols, comment, extra_prims, settings))
    with open(os.path.join(d, "check.py"), "w") as f:
        f.write(check_text(name, cases, cols, comment, tail=tail, helpers=helpers))
