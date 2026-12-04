"""Framework for the M04 native Cycles node scenes (tests/scenes/M04_native_*).

A scene is a grid of quads (cell 32 px, 16 px per unit, quads 1.8 units wide), each shaded by a small network of
`cycles:<node>` shaders (the nodes of src/houdini/otls/HdHouCycles.hda). The same cases are written as USD
(scene.usda), as a JSON spec for Blender (tools/blender_native_compare.py builds the equivalent node tree with
Blender's Cycles and renders it) and, from the Blender render, as expected.json: per case the mean and standard
deviation of the quad's centre region. tests/lib/native.py checks a husk render against expected.json and against the
analytic `want` of a case when it has one.

A case is `Case(name, nodes, out, want=None, kind="value")`:
  kind "value"   `out` ("node.output") is a colour / float shown through an Emission node of strength 1: pixel = value
  kind "surface" `out` is a closure used as the surface, lit by a dome light of `dome` (default 1)
  kind "volume"  `out` is a volume closure on a box; the surface is a transparent shader
Nodes are `N(name, cycles_type, {input: value}, bl=<Blender idname>, blp={blender node attrs}, blin={cycles input:
blender socket identifier or index}, blout={cycles output: blender output identifier})`; a value "@node.output"
connects, enum inputs are the Cycles enum names, ramps are `ramp=[(pos, value), ...]` (Houdini ramp parameter).
"""
import json
import os

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REGISTRY = json.load(open(os.path.join(ROOT, "src", "houdini", "cycles_nodes.json")))
NODES = {n["name"]: n for n in REGISTRY["nodes"]}
PX, CELL = 16, 32

USD_TYPE = {"color": "color3f", "float": "float", "int": "int", "uint": "int", "boolean": "int", "vector": "float3",
            "point": "point3f", "normal": "normal3f", "point2": "float2", "string": "string", "closure": "token"}


class N:
    def __init__(self, name, ntype, inputs=None, bl=None, blp=None, blin=None, blout=None, ramps=None):
        self.name, self.type, self.inputs = name, ntype, dict(inputs or {})
        self.bl, self.blp, self.blin, self.blout = bl, dict(blp or {}), dict(blin or {}), dict(blout or {})
        self.ramps = dict(ramps or {})  # parm name -> (basis, [(pos, value)]), value float or (r, g, b)


class Case:
    def __init__(self, name, nodes, out, want=None, kind="value", tol=0.03, dome=1.0, mesh=None, light=None, bl_world=None,
                 skip_blender=False, stat="mean", backdrop=False, std_tol=0.35, bounds=None):
        self.name, self.nodes, self.out, self.want, self.kind, self.tol = name, nodes, out, want, kind, tol
        self.dome, self.mesh, self.light, self.skip_blender, self.stat = dome, mesh, light, skip_blender, stat
        self.std_tol = std_tol
        self.bounds = bounds  # (lo, hi): every channel of the mean must lie in it (smoke checks, no reference)
        self.backdrop = backdrop  # an emissive white quad behind the quad (transparent / volume cases)


def fmt(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return repr(round(v, 6))
    if isinstance(v, (tuple, list)):
        return "(" + ", ".join(fmt(x) for x in v) + ")"
    return str(v)


def socket(node_type, name):
    for s in NODES[node_type]["inputs"]:
        if s["name"] == name:
            return s
    raise KeyError(f"{node_type} has no input {name}")


def usd_input(node, name, value, case):
    """One `inputs:` line (or two for a connection) of a node."""
    if isinstance(value, str) and value.startswith("@"):
        src, out = value[1:].split(".")
        s = socket(node.type, name)
        t = USD_TYPE[s["type"]] if s["type"] != "enum" else "token"
        return [f"                {t} inputs:{name}.connect = </World/Materials/{case.name}/{src}.outputs:{out}>"]
    s = socket(node.type, name)
    t = s["type"]
    if "enum" in s:
        assert value in s["enum"], f"{node.type}.{name}: {value!r} is not one of {list(s['enum'])}"
        return [f'                token inputs:{name} = "{value}"']
    if t == "string":
        if name == "filename":
            return [f"                asset inputs:{name} = @{value}@"]
        text = value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        return [f'                string inputs:{name} = "{text}"']
    return [f"                {USD_TYPE[t]} inputs:{name} = {fmt(value)}"]


def usd_ramp(name, basis, points):
    color = not isinstance(points[0][1], (int, float))
    keys = [p for p, _ in points]
    vals = [v for _, v in points]
    lines = [f"                int inputs:{name} = {len(points)}",
             f'                token inputs:{name}_basis = "{basis}"',
             "                float[] inputs:%s_keys = [%s]" % (name, ", ".join(fmt(k) for k in keys))]
    lines.append(f"                {'color3f[]' if color else 'float[]'} inputs:{name}_values = [" +
                 ", ".join(fmt(v) for v in vals) + "]")
    return lines


def node_text(node, case):
    L = [f'            def Shader "{node.name}"', "            {", f'                uniform token info:id = "cycles:{node.type}"']
    for name, value in node.inputs.items():
        L += usd_input(node, name, value, case)
    for name, (basis, points) in node.ramps.items():
        L += usd_ramp(name, basis, points)
    for o in NODES[node.type]["outputs"]:
        L.append(f"                {USD_TYPE[o['type']]} outputs:{o['name']}")
    L.append("            }")
    return "\n".join(L)


def full_nodes(case):
    """The nodes of the case plus the ones kind adds (emission for values, transparent for volumes)."""
    nodes = list(case.nodes)
    if case.kind == "value":
        nodes.append(N("show", "emission", {"color": "@" + case.out, "strength": 1.0}, bl="ShaderNodeEmission"))
    return nodes


def terminal(case):
    if case.kind == "value":
        return "show.emission", "surface"
    return case.out, "volume" if case.kind == "volume" else "surface"


def material_text(case):
    out, kind = terminal(case)
    L = [f'        def Material "{case.name}"', "        {",
         f"            token outputs:cycles:{kind}.connect = </World/Materials/{case.name}/{out.split('.')[0]}.outputs:{out.split('.')[1]}>"]
    for n in full_nodes(case):
        L.append(node_text(n, case))
    L.append("        }")
    return "\n".join(L)


BACKDROP_MATERIAL = """        def Material "backdrop"
        {
            token outputs:cycles:surface.connect = </World/Materials/backdrop/e.outputs:emission>
            def Shader "e"
            {
                uniform token info:id = "cycles:emission"
                color3f inputs:color = (1, 1, 1)
                float inputs:strength = 1
                token outputs:emission
            }
        }
"""


def backdrop_text(case, cx, cy):
    return (f'    def Mesh "bd_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
            "        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n"
            "        point3f[] points = [(-0.95, -0.95, 0), (0.95, -0.95, 0), (0.95, 0.95, 0), (-0.95, 0.95, 0)]\n"
            '        uniform token subdivisionScheme = "none"\n'
            "        rel material:binding = </World/Materials/backdrop>\n"
            f"        double3 xformOp:translate = ({cx}, {cy}, -3)\n"
            '        uniform token[] xformOpOrder = ["xformOp:translate"]\n    }\n')


def mesh_text(case, cx, cy):
    if case.mesh:
        return case.mesh(case, cx, cy) + (backdrop_text(case, cx, cy) if case.backdrop else "")
    return (backdrop_text(case, cx, cy) if case.backdrop else "") + (f'    def Mesh "q_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
            "        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n"
            "        point3f[] points = [(-0.9, -0.9, 0), (0.9, -0.9, 0), (0.9, 0.9, 0), (-0.9, 0.9, 0)]\n"
            '        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (\n            interpolation = "vertex"\n        )\n'
            '        color3f[] primvars:displayColor = [(0.2, 0.4, 0.6), (0.2, 0.4, 0.6), (0.9, 0.5, 0.1), (0.9, 0.5, 0.1)] (\n'
            '            interpolation = "vertex"\n        )\n'
            '        float[] primvars:height = [0, 0.25, 1, 0.5] (\n            interpolation = "vertex"\n        )\n'
            '        uniform token subdivisionScheme = "none"\n'
            f"        rel material:binding = </World/Materials/{case.name}>\n"
            f"        double3 xformOp:translate = ({cx}, {cy}, 0)\n"
            '        uniform token[] xformOpOrder = ["xformOp:translate"]\n    }\n')


def box_mesh(case, cx, cy):
    """A closed box, for volumes (1.6 wide, 1.6 deep)."""
    return (f'    def Mesh "q_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
            "        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]\n"
            "        int[] faceVertexIndices = [0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 1, 2, 6, 5, 2, 3, 7, 6, 3, 0, 4, 7]\n"
            "        point3f[] points = [(-0.8, -0.8, -0.8), (0.8, -0.8, -0.8), (0.8, 0.8, -0.8), (-0.8, 0.8, -0.8), "
            "(-0.8, -0.8, 0.8), (0.8, -0.8, 0.8), (0.8, 0.8, 0.8), (-0.8, 0.8, 0.8)]\n"
            '        uniform token subdivisionScheme = "none"\n'
            f"        rel material:binding = </World/Materials/{case.name}>\n"
            f"        double3 xformOp:translate = ({cx}, {cy}, 0)\n"
            '        uniform token[] xformOpOrder = ["xformOp:translate"]\n    }\n')


def positions(cases, cols):
    rows = (len(cases) + cols - 1) // cols
    out = []
    for i, c in enumerate(cases):
        cx = -(cols - 1) + 2 * (i % cols)
        cy = (rows - 1) - 2 * (i // cols)
        out.append((cx, cy, CELL * cols // 2 + cx * PX, CELL * rows // 2 - cy * PX))
    return rows, out


def scene_usd(name, cases, cols, comment, dome, light=None):
    rows, pos = positions(cases, cols)
    w, h = CELL * cols, CELL * rows
    L = ["#usda 1.0", "(", '    defaultPrim = "World"', "    metersPerUnit = 1", '    upAxis = "Y"',
         '    renderSettingsPrimPath = "/Render/settings"', ")", ""]
    L += [f"# {x}" for x in comment.strip().splitlines()]
    L += ['def Xform "World"', "{", '    def DomeLight "ambient"', "    {", f"        float inputs:intensity = {dome}", "    }", ""]
    if light:
        L += ['    def DistantLight "sun" (\n        prepend apiSchemas = ["ShapingAPI"]\n    )\n    {',
              f"        float inputs:intensity = {light[0]}", f"        float inputs:angle = 0.5",
              f"        float3 xformOp:rotateXYZ = {fmt(light[1])}", '        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]', "    }", ""]
    L += ['    def Camera "cam"', "    {", '        token projection = "orthographic"',
          f"        float horizontalAperture = {cols * 20}", f"        float verticalAperture = {rows * 20}",
          "        float focalLength = 50", "        double3 xformOp:translate = (0, 0, 20)",
          '        uniform token[] xformOpOrder = ["xformOp:translate"]', "    }", "", '    def Scope "Materials"', "    {"]
    for c in cases:
        L.append(material_text(c))
    if any(c.backdrop for c in cases):
        L.append(BACKDROP_MATERIAL)
    L += ["    }", ""]
    for c, (cx, cy, _, _) in zip(cases, pos):
        L.append(mesh_text(c, cx, cy))
    L += ["}", "", 'def Scope "Render"', "{", '    def RenderSettings "settings"', "    {", "        rel camera = </World/cam>", "        int cycles:max_volume_bounces = 7  # Blender compare: the former delegate default",
          f"        int2 resolution = ({w}, {h})", "        rel products = </Render/product>", "    }", "",
          '    def RenderProduct "product"', "    {", f'        token productName = "{name}.exr"',
          "        rel orderedVars = </Render/color>", "    }", "", '    def RenderVar "color"', "    {",
          '        uniform token dataType = "color4f"', '        uniform string sourceName = "color"',
          '        uniform token sourceType = "raw"', '        string driver:parameters:aov:husk:name = "color"', "    }", "}", ""]
    return "\n".join(L)


def blender_spec(name, cases, cols, dome, light=None):
    rows, pos = positions(cases, cols)
    spec = {"name": name, "cols": cols, "rows": rows, "dome": dome, "light": light, "cases": []}
    for c, (cx, cy, px, py) in zip(cases, pos):
        out, kind = terminal(c)
        spec["cases"].append({
            "name": c.name, "x": cx, "y": cy, "kind": c.kind, "out": out, "mesh": "box" if c.mesh is box_mesh else "quad",
            "skip": c.skip_blender, "backdrop": c.backdrop, "nodes": [
                {"name": n.name, "type": n.type, "bl": n.bl, "blp": n.blp, "blin": n.blin, "blout": n.blout,
                 "inputs": n.inputs, "ramps": {k: [v[0], v[1]] for k, v in n.ramps.items()},
                 "in_sockets": [{"name": s["name"], "ui": s["ui_name"], "type": s["type"], "linkable": bool(s["flags"] & 1)}
                                for s in NODES[n.type]["inputs"]],
                 "out_sockets": [{"name": o["name"], "ui": o["ui_name"]} for o in NODES[n.type]["outputs"]]}
                for n in full_nodes(c)]})
    return spec


def meta(cases, cols):
    rows, pos = positions(cases, cols)
    return {"width": CELL * cols, "height": CELL * rows,
            "cases": [{"name": c.name, "px": px, "py": py, "want": c.want, "tol": c.tol, "std_tol": c.std_tol, "bounds": c.bounds, "kind": c.kind}
                      for c, (_, _, px, py) in zip(cases, pos)]}


def write_scene(name, cases, cols, comment, dome=1.0, light=None, osl=False, gpu=False):
    d = os.path.join(ROOT, "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "scene.usda"), "w").write(scene_usd(name, cases, cols, comment, dome, light))
    json.dump(blender_spec(name, cases, cols, dome, light), open(os.path.join(d, "blender_spec.json"), "w"), indent=1)
    exp = os.path.join(d, "expected.json")
    m = meta(cases, cols)
    if os.path.exists(exp):  # keep the Blender values
        old = json.load(open(exp))
        skipped = {c.name for c in cases if c.skip_blender}
        for c in m["cases"]:
            for oc in old["cases"]:
                if oc["name"] == c["name"] and "blender" in oc and c["name"] not in skipped:
                    c["blender"] = oc["blender"]
    json.dump(m, open(exp, "w"), indent=1)
    open(os.path.join(d, "check.py"), "w").write(
        f"# hython check (generated by tools/make_native_scenes.py): {name}\n"
        "# Native Cycles nodes (info:id cycles:*). Each quad's centre region is compared with Blender 5.2.2's Cycles\n"
        "# (expected.json, rendered by tools/blender_native_compare.py) and with the analytic value of the case when it has one.\n"
        "import os\nimport sys\n\nsys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'lib'))\n"
        "import native  # noqa: E402\n\n"
        f"native.check(sys.argv[1], os.path.dirname(os.path.abspath(__file__)), {name!r})\n"
        + ("\n# the same cases through OSL (CPU): the nodes' OSL shaders and closures\nimport variant  # noqa: E402\n\n"
           "here = os.path.dirname(os.path.abspath(__file__))\n"
           "variant.render(here, 'string cycles:shading_system = \"osl\"', 'osl')\n"
           f"native.check(os.path.join(here, '..', '..', 'out', {name!r}, 'variants', 'osl.exr'), here, {name + ' (OSL)'!r})\n" if osl else "")
        + ("\n# and on the GPUs (CUDA, and OptiX when the build has it), when this machine has one\nimport gpu  # noqa: E402\nimport variant  # noqa: E402\n\n"
           "here = os.path.dirname(os.path.abspath(__file__))\n"
           "if gpu.available():\n    for device in gpu.backends():\n"
           "        os.environ['CYCLES_DEVICE'], os.environ['CYCLES_GPUS'] = device, 'first'\n"
           "        _, meta, _ = variant.render(here, '', 'gpu_' + device)\n"
           "        assert device in meta['device'].lower() or 'nvidia' in meta['device'].lower(), meta['device']\n"
           f"        native.check(os.path.join(here, '..', '..', 'out', {name!r}, 'variants', 'gpu_' + device + '.exr'), here, {name!r} + ' (' + device + ')')\n"
           if gpu else ""))
    print("wrote", d, len(cases), "cases")
