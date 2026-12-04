#!/usr/bin/env python3
"""Writes the scene.usda of the M09 hair test scenes (hair shading, curve overrides, curve deformation blur);
the check.py files are hand written. Usage: python3 tools/make_m9_hair_scenes.py [scene ...] (M09_hair_procedural_color needs hython).

The strand patch is 400 B-spline strands (40 columns of 10, six control points each, slightly fanned) 2.4 units high in front of a floor,
lit by a sun and a dome and seen from a tilted perspective camera. Regions the checks read are fractions of the 64 x 48 image.
`M09_hair_scale` is small here: its check writes the 50 000 strand stage itself (`strand_stage` below is reused by it)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from make_m9_props_scenes import CAM, DOME, HEAD, PLANE, SUN, materials, preview, quad, render_block, world  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")
C = ("C", "color4f", "color4h", "lpe", "C.*[LO]")


def strand_points(columns=40, rows=10, height=2.4):
    """Control points and counts of the strand patch."""
    pts, counts = [], []
    for i in range(columns):
        for j in range(rows):
            x = -2.0 + 4.0 * i / (columns - 1)
            z = -0.5 + 1.0 * j / max(rows - 1, 1)
            for k in range(6):
                t = k / 5
                pts.append((x + 0.15 * math.sin(i * 1.3 + t * 2), t * height, z + 0.2 * t))
            counts.append(6)
    return counts, pts


def vec_list(pts):
    return "[" + ",".join("(%.4f,%.4f,%.4f)" % p for p in pts) + "]"


def hair_prim(name="hair", extra="", width="0.03", basis="bspline", kind="cubic", wrap="pinned", counts=None, pts=None, material="/World/M/h"):
    if counts is None:
        counts, pts = strand_points()
    widths = f'        float[] widths = [{width}] (interpolation = "constant")\n' if width is not None else ""
    return f'''    def BasisCurves "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        uniform token type = "{kind}"
        uniform token basis = "{basis}"
        uniform token wrap = "{wrap}"
        int[] curveVertexCounts = [{",".join(str(c) for c in counts)}]
        point3f[] points = {vec_list(pts)}
{widths}        rel material:binding = <{material}>
{extra}    }}
'''


def karma_material(name, node, inputs=""):
    """A hair material the way Houdini authors it: the shader on outputs:kma:surface (and mtlx:surface)."""
    return f'''        def Material "{name}"
        {{
            token outputs:kma:surface.connect = </World/M/{name}/h.outputs:out>
            token outputs:mtlx:surface.connect = </World/M/{name}/h.outputs:out>
            def Shader "h"
            {{
                uniform token info:id = "{node}"
{inputs}                token outputs:out
            }}
        }}
'''


def inputs(**kw):
    out = ""
    for key, value in kw.items():
        kind = "color3f" if isinstance(value, tuple) else "int" if isinstance(value, int) and not isinstance(value, bool) else "float"
        out += f"                {kind} inputs:{key} = {value}\n"
    return out


def stage(material, hair=None, extra_world="", comment=""):
    return (HEAD + ("\n" + "".join("# " + line + "\n" for line in comment.splitlines()) if comment else "") + world(CAM, materials(preview("grey", "(0.4,0.4,0.4)"), material),
                         quad("floor", PLANE, "grey"), hair or hair_prim(), SUN, DOME, extra_world) +
            render_block([C], spp=64, res=(64, 48)))


def hair_shading():
    return stage(karma_material("h", "kma_hair"), comment="kma_hair with its defaults on the strand patch; check.py renders the variations of Karma's table.")


def hair_inputs():
    return stage(karma_material("h", "kma_hair", inputs(melanin=0.5)),
                 comment="kma_hair at melanin 0.5; check.py varies thicknessScale, base, tint, diffuse and melaninRandomize.")


STANDARD_SURFACE = '''        def Material "h"
        {
            token outputs:mtlx:surface.connect = </World/M/h/h.outputs:out>
            def Shader "h"
            {
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color = (0.5,0.3,0.1)
                token outputs:out
            }
        }
'''


def chiang_material(absorption="(0.6, 1.2, 2.4)"):
    """ND_chiang_hair_bsdf through ND_surface (renders on Karma 22, not on 21)."""
    return f'''        def Material "h"
        {{
            token outputs:mtlx:surface.connect = </World/M/h/surf.outputs:out>
            def Shader "surf"
            {{
                uniform token info:id = "ND_surface"
                token inputs:bsdf.connect = </World/M/h/ch.outputs:out>
                token outputs:out
            }}
            def Shader "ch"
            {{
                uniform token info:id = "ND_chiang_hair_bsdf"
                vector3f inputs:absorption_coefficient = {absorption}
                token outputs:out
            }}
        }}
'''


def hair_mtlx():
    return stage(chiang_material(), comment="ND_chiang_hair_bsdf with a constant absorption through ND_surface. check.py layers the helper nodes over it (melanin\n"
                 "and roughness), and renders kma_fur_2 with medulla_radius 0 against kma_hair and kma_melanin into kma_hair's absorption.")


def fur_medulla():
    return stage(karma_material("h", "kma_fur"),
                 comment="kma_fur with its defaults (medulla_radius 0.5) on the strand patch; check.py renders the medulla inputs and the patch lit from behind.")


def curve_overrides():
    # Three points in front of the strands, to the left, for the width scale of points (the strands span x -2.1 to 2.1)
    points = """    def Points "points" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        point3f[] points = [(-3.4,0.6,3), (-2.9,1.4,3), (-2.4,0.6,3)]
        float[] widths = [0.4] (interpolation = "constant")
        rel material:binding = </World/M/h>
    }
"""
    return stage(STANDARD_SURFACE, extra_world=points,
                 comment="Curves with a standard surface and three points; check.py adds width_scale, curve_basis and removes the widths.")


def hair_scale():
    counts, pts = strand_points(columns=10, rows=10)
    return stage(karma_material("h", "kma_hair", inputs(melanin=0.5)), hair_prim(counts=counts, pts=pts),
                 comment="100 strands; check.py writes the 50 000 strand stage under tests/out and renders it, reporting husk's peak memory.")


def strand_stage(count=50000, side=224, keys=6):
    """USDA of `count` strands in a grid, one B-spline curve of `keys` control points each, for the scale check."""
    pts, counts = [], []
    for i in range(count):
        x = (i % side) * (8.0 / side) - 4.0
        z = (i // side) * (8.0 / side) - 4.0
        for k in range(keys):
            t = k / (keys - 1)
            pts.append((x + 0.04 * math.sin(i * 0.37 + t * 3), t * 2.4, z + 0.2 * t))
        counts.append(keys)
    return (HEAD + world(CAM, materials(preview("grey", "(0.4,0.4,0.4)"), karma_material("h", "kma_hair", inputs(melanin=0.5))),
                         quad("floor", PLANE, "grey"), hair_prim(width="0.01", counts=counts, pts=pts), SUN, DOME) +
            render_block([C], spp=16, res=(64, 48)))


# --- Deformation blur of curves ----------------------------------------------------------------------------------

BLUR_TIMES = (1, 2, 3)  # frames of the point samples; the shutter spans 1.5 to 2.5
BLUR_X = (-1.0, 0.0, 3.0)  # x of the vertical curve at those frames
BLUR_WIDTH = 0.5


def curve_motionblur():
    samples = ",\n".join(f"            {t}: [({x},-3,0), ({x},3,0)]" for t, x in zip(BLUR_TIMES, BLUR_X))
    material = '''        def Material "h"
        {
            token outputs:surface.connect = </World/M/h/s.outputs:surface>
            def Shader "s"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.8, 0.8, 0.8)
                float inputs:roughness = 1
                float inputs:ior = 1
                token outputs:surface
            }
        }
'''
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    startTimeCode = 2
    endTimeCode = 2
    timeCodesPerSecond = 24
    renderSettingsPrimPath = "/Render/settings"
)

# A vertical curve (linear, two points, width {BLUR_WIDTH}) whose points slide sideways: x = {BLUR_X[0]}, {BLUR_X[1]}, {BLUR_X[2]} at frames
# 1, 2, 3 with the shutter open from 1.5 to 2.5. Deformation blur only; the prim has no transform. Orthographic, 16 px per unit.
def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 60
        float focalLength = 50
        double shutter:open = -0.5
        double shutter:close = 0.5
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
{materials(material)}
    def BasisCurves "bar" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        uniform token type = "linear"
        uniform token wrap = "nonperiodic"
        int[] curveVertexCounts = [2]
        point3f[] points.timeSamples = {{
{samples},
        }}
        float[] widths = [{BLUR_WIDTH}] (interpolation = "constant")
        rel material:binding = </World/M/h>
    }}

    def DomeLight "dome"
    {{
        float inputs:intensity = 0.5
    }}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 96)
        rel products = </Render/product>
        int cycles:samples = 128
        bool cycles:adaptive_sampling = 0
    }}

    def RenderProduct "product"
    {{
        token productName = "M09_curve_motionblur.exr"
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
'''


def hair_procedural_color():
    """A real Hair Procedural in its two modes (hython): the guides have a colour each, Cd reaches the strands, and the third row reads it with a Geometry Color."""
    import hou

    from make_m9_instance_scenes import real_scene

    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    stage = hou.node("/stage")
    merge = stage.createNode("merge", "merge")

    def sop_import(name, sop, path):
        si = stage.createNode("sopimport", name)
        si.parm("soppath").set(sop.path())
        si.parm("primpath").set(path)
        si.parm("pathprefix").set(path)
        merge.setNextInput(si)

    def row(name, y, on_prims=False):
        """Skin strip 9 x 1 at height y, seen edge on, and a guide of 8 points on each of its nine faces: red, green and blue by thirds, as one curve prim."""
        grid = geo.createNode("grid", "skin_" + name)
        grid.parm("rows").set(2)
        grid.parm("cols").set(10)
        grid.parm("sizex").set(9)
        grid.parm("sizey").set(1)
        grid.parm("ty").set(y)
        uv = geo.createNode("texture", "uv_" + name)
        uv.setInput(0, grid)
        skin = geo.createNode("attribwrangle", "skinrest_" + name)
        skin.setInput(0, uv)
        skin.parm("class").set(2)
        skin.parm("snippet").set("v@rest = @P;")
        guides = geo.createNode("attribwrangle", "guides_" + name)
        guides.setInput(0, skin)
        guides.parm("class").set(0)
        point_cd, prim_cd = ("", 'setprimattrib(0, "Cd", pr, col);') if on_prims else ('setpointattrib(0, "Cd", pt, col);', "")
        guides.parm("snippet").set(f"""int n = nprimitives(0);
for (int i = 0; i < n; i++) {{
    vector uv = {{0.5, 0.5, 0}};
    vector pos = primuv(0, "P", i, uv);
    vector col = set(i / 3 == 0, i / 3 == 1, i / 3 == 2);
    int pts[];
    for (int k = 0; k < 8; k++) {{
        int pt = addpoint(0, pos + set(0, k / 7.0, 0));
        setpointattrib(0, "rest", pt, pos + set(0, k / 7.0, 0));
        {point_cd}
        setpointattrib(0, "width", pt, 0.03);
        append(pts, pt);
    }}
    int pr = addprim(0, "polyline", pts);
    setprimattrib(0, "skinprim", pr, i);
    setprimattrib(0, "skinprimuv", pr, uv);
    {prim_cd}
}}
for (int i = 0; i < n; i++) removeprim(0, i, 1);
""")
        sop_import("skin_" + name, skin, f"/World/{name}/skin")
        sop_import("guides_" + name, guides, f"/World/{name}/guides")
        return skin, guides

    def strand_parms(node):
        node.parm("guideRadius").set(1.5)
        node.parm("guideMaxCount").set(1)  # each strand follows one guide: one pure colour

    row("generate", 2.7)
    row("primcd", 0.7, on_prims=True)
    row("geomcolor", -3.3)
    skin_def, guides_def = row("deform", -1.3)
    hair = geo.createNode("hairgen::2.0", "hair_deform")
    hair.setInput(0, skin_def)
    hair.setInput(1, guides_def)
    hair.parm("forcecount").set(1)
    hair.parm("count").set(300)
    hair.parm("influenceradius").set(1.5)
    hair.parm("maxguidecount").set(1)
    hair.parm("guidepointattribs").set("Cd")
    rest = geo.createNode("attribwrangle", "hair_rest")
    rest.setInput(0, hair)
    rest.parm("class").set(2)
    rest.parm("snippet").set("v@rest = @P;\nf@width = 0.05;\n")
    rest.setDisplayFlag(True)
    sop_import("hair_deform", rest, "/World/deform/hair")

    last = merge
    for name in ("generate", "primcd", "geomcolor"):
        hp = stage.createNode("houdinihairprocedural", "hp_" + name)
        hp.setInput(0, last)
        hp.parm("procprim").set(f"/World/{name}/hp")
        hp.parm("guideprims").set(f"/World/{name}/guides/curve_0")
        hp.parm("skinprims").set(f"/World/{name}/skin/mesh_0")
        hp.parm("hairCount").set(600)
        hp.parm("override_hairUseDensityAttrib").set(1)
        hp.parm("hairUseDensityAttrib").set(0)
        strand_parms(hp)
        last = hp
    hp = stage.createNode("houdinihairprocedural", "hp_deform")
    hp.setInput(0, last)
    hp.parm("procmode").set(1)
    hp.parm("deformedprims").set("/World/deform/hair/curve_0")
    hp.parm("guideprims").set("/World/deform/guides/curve_0")
    hp.parm("skinprims").set("/World/deform/skin/mesh_0")
    lib = stage.createNode("materiallibrary", "lib")
    lib.setInput(0, hp)
    surf = lib.createNode("mtlxstandard_surface", "geomcolor")
    surf.parm("specular").set(0)
    surf.setNamedInput("base_color", lib.createNode("mtlxgeomcolor", "color"), 0)
    lib.parm("fillmaterials").pressButton()
    lib.parm("geopath1").set("/World/geomcolor/guides/curve_0")  # the procedural writes the strands over its guide prim
    lib.parm("assign1").set(1)
    lib.cook(force=True)
    assert not lib.errors(), lib.errors()
    comment = ('# Hair Procedural LOP (Houdini Procedural: Hair) in a real network, four rows of strands 1 high on a skin strip 9 wide, seen edge on, with guides red, green, blue by\n'
               '# thirds: y = 2.7 Generate, no material; y = 0.7 Generate with Cd on the guide primitives instead of the points (the strands get no Cd; the guide prim keeps one value per\n'
               '# guide, and Karma shows them grey); y = -1.3 Deform of SOP hair (Hair Generate copying Cd from the guides), no material; y = -3.3 Generate with a Geometry Color feeding a\n'
               '# standard_surface. husk runs the procedurals before the delegate; the strands arrive with primvars:displayColor per vertex. Colours measured with Karma 22 and 21.\n'
               '# Generated by tools/make_m9_hair_scenes.py (hython).\n')
    return real_scene(lib, "M09_hair_procedural_color", comment, samples=16, frame=1).GetRootLayer().ExportToString()


SCENES = {
    "M09_hair_procedural_color": hair_procedural_color,
    "M09_hair_shading": hair_shading,
    "M09_hair_inputs": hair_inputs,
    "M09_hair_mtlx": hair_mtlx,
    "M09_fur_medulla": fur_medulla,
    "M09_curve_overrides": curve_overrides,
    "M09_hair_scale": hair_scale,
    "M09_curve_motionblur": curve_motionblur,
}


if __name__ == "__main__":
    for name, make in SCENES.items():
        if len(sys.argv) > 1 and name not in sys.argv[1:]:
            continue
        os.makedirs(os.path.join(ROOT, name), exist_ok=True)
        with open(os.path.join(ROOT, name, "scene.usda"), "w") as f:
            f.write(make())
        print("wrote", name)
