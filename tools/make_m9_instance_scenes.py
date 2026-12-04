#!/usr/bin/env python3
"""Writes the scene.usda of the M09 instance test scenes (packed prims, per-instance primvars, native instance
properties, nested instancers, instance scale and instance motion); the check.py files are hand written.
Usage: python3 tools/make_m9_instance_scenes.py [scene ...]   (M09_packed_prims and M09_packed_geomcolor need hython: run them with
`hython tools/make_m9_instance_scenes.py M09_packed_prims`; the others only need Python)

Every scene looks at an orthographic stage of 12 x 8 units (192 x 128 px, 16 px per unit, x = 0 at px 96, y = 0 at row 64).

`M09_packed_prims` is made by a real SOP Import of packed primitives in the four Packed Primitives modes (Copy to
Points with `pack`, `Cd`, `myval` and `v` on the packed points), exported as the layer stack Houdini hands to husk (the
composition arcs stay), then copied under /World with a camera, a dome light and the render settings. The other scenes
are text."""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

HEAD = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
{time})
'''


def head(start=None, fps=None):
    time = ""
    if start is not None:
        time = f"    startTimeCode = {start}\n    endTimeCode = {start}\n    timeCodesPerSecond = {fps or 24}\n"
    return HEAD.format(time=time)


def cam(shutter=None):
    s = f"        double shutter:open = {shutter[0]}\n        double shutter:close = {shutter[1]}\n" if shutter else ""
    return f'''    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 80
        float focalLength = 50
{s}        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
'''


def dome(intensity):
    return f'''    def DomeLight "dome"
    {{
        float inputs:intensity = {intensity}
    }}
'''


def render(name, samples=32, groups=()):
    """The Render scope; `groups` adds an AOV `C_<group>` = `C.*<L.'group'>` for each light group name."""
    vars_ = "</Render/color>" + "".join(f", </Render/C_{g}>" for g in groups)
    extra = "".join(f'''
    def RenderVar "C_{g}" (
        prepend apiSchemas = ["KarmaRenderVarAPI", "HuskRenderVarAPI"]
    )
    {{
        uniform token dataType = "color3f"
        custom token driver:parameters:aov:format = "color3h"
        custom string driver:parameters:aov:name = "C_{g}"
        uniform string sourceName = "C.*<L.'{g}'>"
        uniform token sourceType = "lpe"
    }}
''' for g in groups)
    return f'''def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 128)
        rel products = </Render/product>
        int cycles:samples = {samples}
        bool cycles:adaptive_sampling = 0
    }}

    def RenderProduct "product"
    {{
        token productName = "{name}.exr"
        rel orderedVars = [{vars_}]
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}{extra}
}}
'''


def quad_mesh(name, half=0.7, material=None, extra="", indent="            ", size=None):
    """A square facing the camera, `half` * 2 wide, around the origin."""
    h = half
    bind = f'\n{indent}    rel material:binding = <{material}>' if material else ""
    api = '(\n' + indent + '    prepend apiSchemas = ["MaterialBindingAPI"]\n' + indent + ')\n' if material else "\n"
    return f'''{indent}def Mesh "{name}" {api if material else ""}{indent}{{
{indent}    int[] faceVertexCounts = [4]
{indent}    int[] faceVertexIndices = [0, 1, 2, 3]
{indent}    point3f[] points = [({-h}, {-h}, 0), ({h}, {-h}, 0), ({h}, {h}, 0), ({-h}, {h}, 0)]
{indent}    uniform token subdivisionScheme = "none"{bind}
{extra}{indent}}}
'''


def preview_material(name, reader, varname, result="float"):
    """UsdPreviewSurface whose diffuse colour is a UsdPrimvarReader of `varname`; under a dome of 1 the pixel is the value."""
    out = {"UsdPrimvarReader_float": "float", "UsdPrimvarReader_float3": "color3f"}[reader]
    return f'''        def Material "{name}"
        {{
            token outputs:surface.connect = </World/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor.connect = </World/Materials/{name}/read.outputs:result>
                float inputs:roughness = 1
                float inputs:ior = 1
                token outputs:surface
            }}
            def Shader "read"
            {{
                uniform token info:id = "{reader}"
                string inputs:varname = "{varname}"
                {out} outputs:result
            }}
        }}
'''


def mtlx_geomprop_material(name, varname):
    return f'''        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color.connect = </World/Materials/{name}/read.outputs:out>
                float inputs:specular = 0
                token outputs:out
            }}
            def Shader "read"
            {{
                uniform token info:id = "ND_geompropvalue_color3"
                string inputs:geomprop = "{varname}"
                color3f outputs:out
            }}
        }}
'''


def grey_material(name="grey"):
    return f'''        def Material "{name}"
        {{
            token outputs:surface.connect = </World/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.8, 0.8, 0.8)
                float inputs:roughness = 1
                float inputs:ior = 1
                token outputs:surface
            }}
        }}
'''


def vec(points):
    return "[" + ", ".join("(%s)" % ", ".join(("%g" % c) for c in p) for p in points) + "]"


def instancer(name, positions, proto, primvars="", extra="", protos_indent="        "):
    """A PointInstancer of one prototype (`proto` is the prim text of the prototype, a child of Protos)."""
    n = len(positions)
    return f'''    def PointInstancer "{name}"
    {{
        rel prototypes = [</World/{name}/Protos/proto>]
        int[] protoIndices = [{", ".join("0" * 1 for _ in range(n))}]
        point3f[] positions = {vec(positions)}
{primvars}{extra}        def Scope "Protos"
        {{
{proto}        }}
    }}
'''


def instance_primvar(typ, name, values, interp="vertex"):
    return f'        {typ}[] primvars:{name} = {values} (interpolation = "{interp}")\n'


def write(name, text):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(text)
    print("wrote", name)


# ---------------------------------------------------------------------------------------------------------------------
def instance_primvars():
    row = [-4.5, -1.5, 1.5, 4.5]
    mats = ('    def Scope "Materials"\n    {\n' + preview_material("f", "UsdPrimvarReader_float", "myval") +
            preview_material("c", "UsdPrimvarReader_float3", "tint") + mtlx_geomprop_material("g", "tint") + "    }\n")
    own = instancer(
        "own", [(x, -3, 0) for x in row[:2]],
        quad_mesh("proto", material="/World/Materials/f", extra='            float primvars:myval = 0.9 (interpolation = "constant")\n'),
        instance_primvar("float", "myval", "[0.2, 0.5]"))
    body = (cam() + dome(1) + mats +
            instancer("floats", [(x, 3, 0) for x in row], quad_mesh("proto", material="/World/Materials/f"),
                      instance_primvar("float", "myval", "[0.1, 0.4, 0.7, 1.0]")) +
            instancer("tints_a", [(x, 1, 0) for x in row[:2]], quad_mesh("proto", material="/World/Materials/c"),
                      instance_primvar("color3f", "tint", "[(1, 0, 0), (0, 0.5, 1)]")) +
            instancer("tints_b", [(x, 1, 0) for x in row[2:]], quad_mesh("proto", material="/World/Materials/g"),
                      instance_primvar("color3f", "tint", "[(0, 1, 0), (1, 1, 0)]")) +
            instancer("display", [(x, -1, 0) for x in row], quad_mesh("proto"),
                      instance_primvar("color3f", "displayColor", "[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]")) +
            own)
    comment = ('# Per-instance primvars of PointInstancers (12 x 8 units, 16 px per unit, dome 1: the pixel is the value). Row y = 3: float\n'
               '# `myval` 0.1, 0.4, 0.7, 1.0 read by UsdPrimvarReader_float. Row y = 1: color3f `tint` read by UsdPrimvarReader_float3 (left) and\n'
               '# by ND_geompropvalue_color3 (right). Row y = -1: `displayColor` on squares without a material. Row y = -3: the prototype has\n'
               '# its own constant `myval` 0.9, the instances carry 0.2 and 0.5: the prototype wins.\n')
    write("M09_instance_primvars", head() + comment + 'def Xform "World"\n{\n' + body + "}\n" + render("M09_instance_primvars"))


def instance_scale_stage(n):
    """The 100 000 instance stage of M09_instance_scale: n single-quad instances on a grid, each with a float `myval`."""
    cols = 400
    pts, vals = [], []
    for i in range(n):
        pts.append(((i % cols) * 0.03 - 6.0 + 0.015, (i // cols) * 0.03 - 3.8, 0.0))
        vals.append(((i * 7) % 100) / 100.0)
    mats = '    def Scope "Materials"\n    {\n' + preview_material("f", "UsdPrimvarReader_float", "myval") + "    }\n"
    inst = instancer("grid", pts, quad_mesh("proto", half=0.012, material="/World/Materials/f"),
                     instance_primvar("float", "myval", "[" + ", ".join("%g" % v for v in vals) + "]"))
    return head() + 'def Xform "World"\n{\n' + cam() + dome(1) + mats + inst + "}\n" + render("scale", 16)


def instance_scale():
    comment = ('# 100 single-quad instances with a float `myval` each, read by a material. check.py writes the 100 000 instance stage\n'
               '# (tools/make_m9_instance_scenes.py, instance_scale_stage) under tests/out, renders it and reports husk\'s peak memory.\n')
    text = instance_scale_stage(100).replace(head(), head() + comment, 1).replace("scale.exr", "M09_instance_scale.exr")
    write("M09_instance_scale", text)


# ---------------------------------------------------------------------------------------------------------------------
def native_instance_props():
    xs = [-5, -3, -1, 1, 3, 5]
    props = {
        0: "",
        1: '        string primvars:karma:object:rendervisibility = "-primary" (interpolation = "constant")\n',
        2: '        int primvars:karma:object:holdoutmode = 1 (interpolation = "constant")\n',
        3: '        string primvars:cycles:object:holdout_mode = "matte" (interpolation = "constant")\n',
        4: '        string primvars:cycles:object:rendervisibility = "primary|shadow" (interpolation = "constant")\n',
        5: '        string primvars:karma:object:rendervisibility = "shadow" (interpolation = "constant")\n',
    }
    inst = ""
    for i, x in enumerate(xs):
        inst += f'''    def "i{i}" (
        instanceable = true
        references = </Prototypes/ball>
    )
    {{
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
{props[i]}    }}
'''
    # emitters in light groups: a point instancer with a group per instance, and a native instance with Karma's name
    glow_mat = '''    def Scope "Materials"
    {
        def Material "glow"
        {
            token outputs:surface.connect = </World/Materials/glow/surf.outputs:surface>
            def Shader "surf"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0, 0, 0)
                color3f inputs:emissiveColor = (1.0, 0.5, 0.25)
                float inputs:roughness = 1
                float inputs:ior = 1.5
                token outputs:surface
            }
        }
    }
'''
    groups = instancer("groups", [(-4, -2.5, 0), (-2, -2.5, 0)],
                       '            def Sphere "proto" (\n                prepend apiSchemas = ["MaterialBindingAPI"]\n            )\n            {\n'
                       '                double radius = 0.8\n                rel material:binding = </World/Materials/glow>\n            }\n',
                       '        string[] primvars:cycles:object:lightgroup = ["a", "b"] (interpolation = "vertex")\n')
    inst += '''    def "i6" (
        instanceable = true
        references = </Prototypes/glow>
    )
    {
        double3 xformOp:translate = (2, -2.5, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        string primvars:karma:object:lpetag = "b" (interpolation = "constant")
    }
'''
    comment = ('# Object properties on single native instance roots (they reach the delegate as instance primvars). Balls at x = -5, -3, -1, 1, 3, 5:\n'
               '# i0 plain, i1 karma rendervisibility -primary (hidden from the camera), i2 karma holdoutmode 1 (matte), i3 cycles holdout_mode\n'
               '# matte, i4 cycles rendervisibility primary|shadow (seen), i5 karma rendervisibility shadow (not seen). The instances without the\n'
               '# attribute keep the defaults. Below, emissive balls in light groups (AOVs C_a and C_b = C.*<L.\'a\'>, C.*<L.\'b\'>): a point\n'
               '# instancer whose instances carry cycles:object:lightgroup "a" and "b", and a native instance with karma:object:lpetag "b".\n')
    body = (cam() + dome(1) + glow_mat + inst + groups)
    protos = '''class Xform "Prototypes"
{
    def Xform "ball"
    {
        def Sphere "geom"
        {
            double radius = 0.8
            color3f[] primvars:displayColor = [(0.8, 0.2, 0.2)]
        }
    }
    def Xform "glow"
    {
        def Sphere "geom" (
            prepend apiSchemas = ["MaterialBindingAPI"]
        )
        {
            double radius = 0.8
            rel material:binding = </World/Materials/glow>
        }
    }
}
'''
    write("M09_native_instance_props", head() + comment + 'def Xform "World"\n{\n' + body + "}\n" + protos + render("M09_native_instance_props", groups=("a", "b")))


# ---------------------------------------------------------------------------------------------------------------------
def nested(name, outer_positions, inner_positions, inner_proto, outer_extra="", inner_extra="", outer_count=2):
    """An outer point instancer whose prototype is an inner point instancer. `outer_positions` is the USDA text of the outer
    `positions` (a value or a `.timeSamples` dictionary); the inner prototype is indented to sit two instancers deep."""
    inner = instancer("inner", inner_positions, inner_proto.replace("            ", "                    "), inner_extra)
    inner = "\n".join(("        " + l if l else l) for l in inner.splitlines()) + "\n"
    inner = inner.replace("</World/inner/Protos/proto>", f"</World/{name}/Protos/inner/Protos/proto>")
    return f'''    def PointInstancer "{name}"
    {{
        rel prototypes = [</World/{name}/Protos/inner>]
        int[] protoIndices = [{", ".join("0" * 1 for _ in range(outer_count))}]
        {outer_positions}
{outer_extra}        def Scope "Protos"
        {{
{inner}        }}
    }}
'''


def nested_instance_primvars():
    mats = '    def Scope "Materials"\n    {\n' + preview_material("f", "UsdPrimvarReader_float", "myval") + "    }\n"
    inner_proto = quad_mesh("proto", half=0.45, material="/World/Materials/f", indent="            ")

    def group(name, y, outer_primvars, inner_primvars):
        """Outer instancer: two instances, 6 units apart in x; its prototype is the inner instancer: three instances."""
        return nested(name, f"point3f[] positions = [(-3, {y}, 0), (3, {y}, 0)]", [(-1.5, 0, 0), (0, 0, 0), (1.5, 0, 0)], inner_proto,
                      outer_primvars, inner_primvars)

    body = (cam() + dome(1) + mats +
            group("outer_only", 2.5, instance_primvar("float", "myval", "[0.2, 0.8]"), "") +
            group("both", 0.5, instance_primvar("float", "myval", "[0.2, 0.8]"), instance_primvar("float", "myval", "[0.4, 0.55, 0.7]")) +
            group("own_names", -1.5, instance_primvar("float", "myval", "[0.2, 0.8]"),
                  instance_primvar("color3f", "displayColor", "[(1, 0, 0), (0, 1, 0), (0, 0, 1)]")))
    comment = ('# Nested point instancers: the outer one has two instances (x = -3 and 3) of a prototype that is an inner point instancer of three\n'
               '# instances (x = -1.5, 0, 1.5 inside). Row y = 2.5: `myval` 0.2 and 0.8 on the outer instancer only: the three inner instances of each\n'
               '# outer instance read its value. Row y = 0.5: `myval` on both, the inner values 0.4, 0.55, 0.7 win. Row y = -1.5: the outer\n'
               '# `myval` and the inner `displayColor`, both reach the instances (squares without a material show the colour; the material\n'
               '# is bound to all of them, so they show `myval`).\n')
    write("M09_nested_instance_primvars", head() + comment + 'def Xform "World"\n{\n' + body + "}\n" + render("M09_nested_instance_primvars"))


# ---------------------------------------------------------------------------------------------------------------------
def quat_z(degrees):
    import math
    a = math.radians(degrees) / 2
    return "(%.6f, 0, 0, %.6f)" % (math.cos(a), math.sin(a))


def instance_motion():
    mats = '    def Scope "Materials"\n    {\n' + grey_material() + "    }\n"
    sq = quad_mesh("proto", half=0.5, material="/World/Materials/grey")
    bar = quad_mesh("proto", half=1, material="/World/Materials/grey").replace(
        "(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)", "(-2, -0.25, 0), (2, -0.25, 0), (2, 0.25, 0), (-2, 0.25, 0)")
    # time-sampled positions: a square sliding 3 units per frame (x = -6, -3, 0 at frames 1, 2, 3)
    slide = instancer("slide", [(0, 0, 0)], sq)
    slide = slide.replace("point3f[] positions = [(0, 0, 0)]",
                          "point3f[] positions.timeSamples = {1: [(-6, 3, 0)], 2: [(-3, 3, 0)], 3: [(0, 3, 0)]}")
    # time-sampled orientations: a bar turning 60 degrees per frame about its centre
    turn = instancer("turn", [(3, 0.5, 0)], bar)
    turn = turn.replace("        def Scope", "        quath[] orientations.timeSamples = {1: [%s], 2: [%s], 3: [%s]}\n        def Scope" % (
        quat_z(-60), quat_z(0), quat_z(60)), 1)
    # velocities of 72 units per second (3 per frame), blurred only when the instancer asks
    vel = instancer("velocity", [(-3, 1, 0)], sq,
                    extra='        vector3f[] velocities = [(72, 0, 0)]\n        int primvars:karma:object:instance_vblur = 1 (interpolation = "constant")\n')
    still = instancer("no_vblur", [(-3, -0.5, 0)], sq, extra='        vector3f[] velocities = [(72, 0, 0)]\n')
    native = '''    def "native" (
        instanceable = true
        references = </Prototypes/square>
    )
    {
        double3 xformOp:translate.timeSamples = {1: (-6, -2.5, 0), 2: (-3, -2.5, 0), 3: (0, -2.5, 0)}
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
'''
    proto = 'class Xform "Prototypes"\n{\n    def Xform "square"\n    {\n' + sq.replace("            ", "        ", 1).replace("\n            ", "\n        ") + "    }\n}\n"
    comment = ('# Instance motion blur, shutter of one frame centred on frame 2 (samples at frames 1 and 3), 24 fps, 16 px per unit. Left column\n'
               '# (x = -3), a 1 unit square: y = 3 a PointInstancer whose `positions` are time-sampled, 3 units per frame; y = 1 `velocities` of 72 units\n'
               '# per second (3 per frame) with primvars:karma:object:instance_vblur = 1; y = -0.5 the same velocities without the switch (sharp,\n'
               '# as Karma blurs velocities only when asked); y = -2.5 a native instance whose root translation is time-sampled like the first.\n'
               '# Right: a 4 x 0.5 bar at (3, 0.5) whose `orientations` are time-sampled, turning 60 degrees per frame about its centre; y = -2.5 a nested\n'
               '# instancer: the outer one (time-sampled `positions`, 1.5 units per frame) places an inner one of two squares 1.5 apart.\n')
    # nested: the outer instancer moves 1.5 units per frame, the inner one places two squares 1.5 apart
    pair = nested("pair", "point3f[] positions.timeSamples = {1: [(1.5, -2.5, 0)], 2: [(3, -2.5, 0)], 3: [(4.5, -2.5, 0)]}",
                  [(-0.75, 0, 0), (0.75, 0, 0)], sq, outer_count=1)
    body = cam((-0.5, 0.5)) + dome(0.5) + mats + slide + turn + vel + still + native + pair
    write("M09_instance_motion", head(2, 24) + comment + 'def Xform "World"\n{\n' + body + "}\n" + proto + render("M09_instance_motion", 64))


# ---------------------------------------------------------------------------------------------------------------------
def packed_prims():
    import hou
    from pxr import Sdf, Usd, UsdGeom, Gf

    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    box = geo.createNode("box", "box")
    for p in ("sizex", "sizey", "sizez"):
        box.parm(p).set(0.8)
    pts = geo.createNode("add", "pts")
    pts.parm("points").set(3)
    for i, x in enumerate([-2, 0, 2]):
        pts.parm("pt%dx" % i).set(x)
    cp = geo.createNode("copytopoints::2.0", "cp")
    cp.setInput(0, box)
    cp.setInput(1, pts)
    cp.parm("pack").set(1)
    wr = geo.createNode("attribwrangle", "attribs")
    wr.setInput(0, cp)
    wr.parm("class").set(2)  # points: the packed primitives are points too
    wr.parm("snippet").set("v@Cd = set(@ptnum==0, @ptnum==1, @ptnum==2);\nf@myval = 0.1 + 0.4*@ptnum;\nv@v = set(1,0,0)*(@ptnum+1);\n")
    wr.setDisplayFlag(True)
    wr.setRenderFlag(True)

    stage = hou.node("/stage")
    modes = ["pointinstancer", "nativeinstances", "xforms", "unpack"]
    merge = stage.createNode("merge", "merge")
    for i, mode in enumerate(modes):
        si = stage.createNode("sopimport", "si_" + mode)
        si.parm("soppath").set(wr.path())
        si.parm("primpath").set("/World/" + mode)
        si.parm("pathprefix").set("/World/" + mode)
        si.parm("enable_packedhandling").set(1)
        si.parm("packedhandling").set(mode)
        merge.setInput(i, si)
    merge.cook(force=True)
    src = Sdf.Layer.CreateAnonymous(".usda")
    src.TransferContent(merge.stage().Flatten()) if False else None
    tmp = os.path.join(os.environ.get("TMPDIR", "/tmp"), "m9_packed_prims_src.usda")
    merge.stage().Export(tmp)
    geo_layer = Sdf.Layer.FindOrOpen(tmp)

    comment = ('# Packed primitives through a real SOP Import (Copy to Points with Pack, then Cd, myval and v on the packed points), in the four Packed\n'
               '# Primitives modes, one per row, three 0.8 cubes at x = -2, 0, 2: y = 3 pointinstancer (a PointInstancer), y = 1 nativeinstances\n'
               '# (instanceable Xforms with constant primvars), y = -1 xforms (an Xform with a Mesh child), y = -3 unpack (plain meshes).\n'
               '# Cd becomes displayColor (red, green, blue), v velocities (pointinstancer) or v. Dome 0.5: the pixel is half the colour.\n'
               '# Generated by tools/make_m9_instance_scenes.py (hython).\n')
    scene = Sdf.Layer.CreateAnonymous(".usda")
    scene.ImportFromString(head() + comment + 'def Xform "World"\n{\n' + cam() + dome(0.5) + "}\n" + render("M09_packed_prims"))
    for i, mode in enumerate(modes):
        Sdf.CopySpec(geo_layer, "/World/" + mode, scene, "/World/" + mode)
    for prim in geo_layer.rootPrims:
        if prim.name != "World" and prim.name != "HoudiniLayerInfo":
            Sdf.CopySpec(geo_layer, prim.path, scene, prim.path)
    s = Usd.Stage.Open(scene)
    for i, mode in enumerate(modes):
        xf = UsdGeom.Xformable(s.GetPrimAtPath("/World/" + mode))
        xf.AddTranslateOp().Set(Gf.Vec3d(0, [3, 1, -1, -3][i], 0))
    d = os.path.join(ROOT, "M09_packed_prims")
    os.makedirs(d, exist_ok=True)
    s.GetRootLayer().Export(os.path.join(d, "scene.usda"))
    print("wrote M09_packed_prims")


# ---------------------------------------------------------------------------------------------------------------------
def real_scene(lop, name, comment, samples=32, intensity=0.5, frame=None):
    """The stage of a LOP node as the layer stack Houdini hands to husk, under /World with the camera, a dome and the render settings."""
    from pxr import Sdf, Usd

    tmp = os.path.join(os.environ.get("TMPDIR", "/tmp"), name + "_src.usda")
    lop.stage().Export(tmp)
    src = Sdf.Layer.FindOrOpen(tmp)
    src.Reload()
    scene = Sdf.Layer.CreateAnonymous(".usda")
    scene.ImportFromString(head(frame) + comment + 'def Xform "World"\n{\n' + cam() + dome(intensity) + "}\n" + render(name, samples))
    for prim in src.rootPrims:
        if prim.name == "World":
            for child in prim.nameChildren:
                Sdf.CopySpec(src, child.path, scene, child.path)
        elif prim.name != "HoudiniLayerInfo":
            Sdf.CopySpec(src, prim.path, scene, prim.path)
    return Usd.Stage.Open(scene)


def write_real_scene(stage, name):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    stage.GetRootLayer().Export(os.path.join(d, "scene.usda"))
    print("wrote", name)


def packed_geomcolor():
    import hou
    from pxr import Gf, UsdGeom

    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    pts = geo.createNode("add", "pts")
    pts.parm("points").set(3)
    for i, x in enumerate([-1.5, 0, 1.5]):
        pts.parm("usept%d" % i).set(1)
        pts.parm("pt%dx" % i).set(x)
    target = geo.createNode("attribwrangle", "cd")
    target.setInput(0, pts)
    target.parm("class").set(2)
    target.parm("snippet").set("v@Cd = set(@ptnum==0, @ptnum==1, @ptnum==2);\n")

    box = geo.createNode("box", "box")
    for p in ("sizex", "sizey", "sizez"):
        box.parm(p).set(0.8)
    curves = geo.createNode("attribwrangle", "curves")
    curves.parm("class").set(0)
    curves.parm("snippet").set("for (int c = 0; c < 40; c++) { int pts[]; float x = -0.4 + 0.8*c/39.0;\n"
                               "  for (int k = 0; k < 4; k++) { int p = addpoint(0, set(x, -0.4 + 0.8*k/3.0, 0)); append(pts, p); setpointattrib(0, \"width\", p, 0.03); }\n"
                               "  addprim(0, \"polyline\", pts); }\n")
    points = geo.createNode("attribwrangle", "points")
    points.parm("class").set(0)
    points.parm("snippet").set("for (int c = 0; c < 64; c++) { int p = addpoint(0, set(-0.35 + 0.1*(c%8), -0.35 + 0.1*(c/8), 0)); setpointattrib(0, \"width\", p, 0.12); }\n")
    sphere = geo.createNode("sphere", "sphere")
    sphere.parm("type").set(0)  # a primitive sphere: a Sphere prim in USD
    sphere.parm("scale").set(0.4)

    def copied(source):
        cp = geo.createNode("copytopoints::2.0")
        cp.setInput(0, source)
        cp.setInput(1, target)
        cp.parm("resettargetattribs").pressButton()  # what a new node has in the GUI: Cd is carried from the target points
        cp.parm("pack").set(1)
        return cp

    rows = [("box_pointinstancer", box, "pointinstancer", True, -3.5, 3),
            ("box_nativeinstances", box, "nativeinstances", True, -3.5, 1),
            ("box_xforms", box, "xforms", True, -3.5, -1),
            ("box_unpack", box, "unpack", True, -3.5, -3),
            ("curves_xforms", curves, "xforms", False, 3.5, 3),
            ("curves_pointinstancer", curves, "pointinstancer", True, 3.5, 1),
            ("points_xforms", points, "xforms", False, 3.5, -1),
            ("sphere_nativeinstances", sphere, "nativeinstances", True, 3.5, -3)]
    stage = hou.node("/stage")
    merge = stage.createNode("merge", "merge")
    sops = {}
    for i, (name, source, mode, _, _, _) in enumerate(rows):
        sops.setdefault(source, copied(source))
        si = stage.createNode("sopimport", name)
        si.parm("soppath").set(sops[source].path())
        si.parm("primpath").set("/World/" + name)
        si.parm("pathprefix").set("/World/" + name)
        si.parm("enable_packedhandling").set(1)
        si.parm("packedhandling").set(mode)
        merge.setInput(i, si)
    lib = stage.createNode("materiallibrary", "lib")
    lib.setInput(0, merge)
    lib.parm("matpathprefix").set("/World/M/")
    surf = lib.createNode("mtlxstandard_surface", "geomcolor")
    surf.parm("specular").set(0)
    surf.setNamedInput("base_color", lib.createNode("mtlxgeomcolor", "color"), 0)
    lib.parm("fillmaterials").pressButton()
    lib.parm("geopath1").set(" ".join("/World/" + r[0] for r in rows if r[3]))
    lib.parm("assign1").set(1)
    lib.cook(force=True)
    assert not lib.errors(), lib.errors()

    comment = ('# Packed primitives with the point colour read by a material, through a real network: Add + Cd, Copy to Points with Pack and Instance (Cd\n'
               '# carried from the target points), SOP Import, Material Library with a standard_surface whose base_color is a Geometry Color (ND_geomcolor_color3).\n'
               '# Left column, x = -3.5: boxes in the four Packed Primitives modes, y = 3 pointinstancer, 1 nativeinstances, -1 xforms, -3 unpack. Right column, x = 3.5:\n'
               '# y = 3 curves, xforms, no material; y = 1 curves, pointinstancer, Geometry Color; y = -1 points, xforms, no material; y = -3 primitive spheres, nativeinstances,\n'
               '# Geometry Color. Each row has red, green, blue at -1.5, 0, 1.5 from its centre. Dome 0.5: the pixel is half the colour, measured with Karma 22 the same hue in every cell.\n'
               '# Generated by tools/make_m9_instance_scenes.py (hython).\n')
    s = real_scene(lib, "M09_packed_geomcolor", comment)
    for name, _, _, _, x, y in rows:
        UsdGeom.Xformable(s.GetPrimAtPath("/World/" + name)).AddTranslateOp().Set(Gf.Vec3d(x, y, 0))
    write_real_scene(s, "M09_packed_geomcolor")


def geomcolor():
    def material(name, node, out="out", kind="color3f", extra="", base="base_color"):
        other = '            color3f inputs:base_color = (1, 1, 1)\n' if base == "base" else '            float inputs:base = 1\n'
        inner = "float" if base == "base" else "color3f"
        return f'''        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/M/{name}/s.outputs:out>
            def Shader "s"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
    {other}                float inputs:specular = 0
                {inner} inputs:{base}.connect = </World/M/{name}/c.outputs:{out}>
                token outputs:out
            }}
            def Shader "c"
            {{
                uniform token info:id = "{node}"
{extra}                {kind} outputs:{out}
            }}
        }}
'''

    mats = (material("color3", "ND_geomcolor_color3") +
            material("index1", "ND_geomcolor_color3", extra='                int inputs:index = 1\n') +
            material("float", "ND_geomcolor_float", kind="float", base="base") +
            material("prop", "ND_geompropvalue_color3", extra='                string inputs:geomprop = "displayColor"\n') +
            material("reader", "UsdPrimvarReader_float3", out="result", kind="float3", extra='                string inputs:varname = "displayColor"\n'))
    # color4 goes through a convert node, as it has to in a network
    mats += '''        def Material "color4"
        {
            token outputs:mtlx:surface.connect = </World/M/color4/s.outputs:out>
            def Shader "s"
            {
                uniform token info:id = "ND_standard_surface_surfaceshader"
                float inputs:base = 1
                float inputs:specular = 0
                color3f inputs:base_color.connect = </World/M/color4/to3.outputs:out>
                token outputs:out
            }
            def Shader "to3"
            {
                uniform token info:id = "ND_convert_color4_color3"
                color4f inputs:in.connect = </World/M/color4/c.outputs:out>
                color3f outputs:out
            }
            def Shader "c"
            {
                uniform token info:id = "ND_geomcolor_color4"
                color4f outputs:out
            }
        }
'''

    def bound(material_name):
        return f'''(
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/M/{material_name}>
'''

    def cell(name, x, y, material_name, color=""):
        return f'''    def Mesh "{name}" {bound(material_name)}        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [({x - 0.7}, {y - 0.7}, 0), ({x + 0.7}, {y - 0.7}, 0), ({x + 0.7}, {y + 0.7}, 0), ({x - 0.7}, {y + 0.7}, 0)]
        uniform token subdivisionScheme = "none"
{color}    }}
'''

    def strands(name, x, y, material_name, color=""):
        n = 30
        pts = ", ".join(f"({x - 0.7 + 1.4 * i / (n - 1):.4f}, {y + dy}, 0)" for i in range(n) for dy in (-0.7, 0.7))
        return f'''    def BasisCurves "{name}" {bound(material_name)}        uniform token type = "linear"
        int[] curveVertexCounts = [{", ".join(["2"] * n)}]
        point3f[] points = [{pts}]
        float[] widths = [0.06] (interpolation = "constant")
{color}    }}
'''

    constant = '        color3f[] primvars:displayColor = [(0.8, 0.4, 0.1)]\n'
    uniform = '        color3f[] primvars:displayColor = [(0.1, 0.4, 0.8)] (interpolation = "uniform")\n'
    vertex = '        color3f[] primvars:displayColor = [(1, 0, 0), (1, 0, 0), (0, 1, 0), (0, 1, 0)] (interpolation = "vertex")\n'
    curve_vertex = '        color3f[] primvars:displayColor = [%s] (interpolation = "vertex")\n' % ", ".join(["(0, 1, 0), (0, 1, 0)"] * 30)
    cells = (cell("none", -4, 2, "color3") + cell("constant", -2, 2, "color3", constant) + cell("uniform", 0, 2, "color3", uniform) +
             cell("vertex", 2, 2, "color3", vertex) + cell("index1", 4, 2, "index1", constant) +
             cell("color4", -4, 0, "color4", constant) + cell("color4_none", -2, 0, "color4") + cell("float", 0, 0, "float", constant) +
             cell("float_none", 2, 0, "float") + cell("prop_none", 4, 0, "prop") +
             cell("reader_none", -4, -2, "reader") + strands("curves_none", -2, -2, "color3") + strands("curves_vertex", 0, -2, "color3", curve_vertex))
    instances = '''    def PointInstancer "instances" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/M/color3>
        point3f[] positions = [(2, -2, 0), (4, -2, 0)]
        int[] protoIndices = [0, 0]
        rel prototypes = </World/instances/proto>
        color3f[] primvars:displayColor = [(0.1, 0.4, 0.8), (0.8, 0.4, 0.1)] (interpolation = "vertex")
        def Mesh "proto"
        {
            int[] faceVertexCounts = [4]
            int[] faceVertexIndices = [0, 1, 2, 3]
            point3f[] points = [(-0.7, -0.7, 0), (0.7, -0.7, 0), (0.7, 0.7, 0), (-0.7, 0.7, 0)]
            uniform token subdivisionScheme = "none"
        }
    }
'''
    comment = ('# What ND_geomcolor_* reads, measured with Karma 22 under a dome of 1 (the pixel is the value): displayColor of any interpolation, white on a prim without one\n'
               '# (`index` ignored; the float version is the first channel), while a reader of `displayColor` by name stays black. y = 2: no colour, constant, uniform, vertex (red to\n'
               '# green), index 1. y = 0: color4, color4 without colour, float (as base), float without colour, geompropvalue without colour. y = -2: UsdPrimvarReader_float3 without\n'
               '# colour, curves without colour, curves with vertex colour, two instances with a colour each. Generated by tools/make_m9_instance_scenes.py.\n')
    write("M09_geomcolor", head() + comment + 'def Xform "World"\n{\n' + cam() + dome(1) + '    def Scope "M"\n    {\n' + mats + "    }\n" + cells + instances + "}\n" + render("M09_geomcolor", 16))


SCENES = {
    "M09_packed_prims": packed_prims,
    "M09_packed_geomcolor": packed_geomcolor,
    "M09_geomcolor": geomcolor,
    "M09_instance_primvars": instance_primvars,
    "M09_native_instance_props": native_instance_props,
    "M09_nested_instance_primvars": nested_instance_primvars,
    "M09_instance_scale": instance_scale,
    "M09_instance_motion": instance_motion,
}

if __name__ == "__main__":
    for name in (sys.argv[1:] or list(SCENES)):
        SCENES[name]()
