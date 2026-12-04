#!/usr/bin/env python3
"""Writes the scene.usda of the M09 render-settings scenes: Karma's default geometry settings (`karma:object:*` on the
RenderSettings prim, a fallback for every object) and `karma:global:overrideobject` (which turns the fallback of the names it
matches into an override). The check.py files are hand written. Usage: python3 tools/make_m9_settings_scenes.py [scene ...]

Both scenes share one layout, seen by an orthographic camera at 16 px per unit (192 x 128, centre (96, 64)):

    top row (y = 2):     sphere s0 (-4.5)   sphere s1 (-1.5)   curve c0 (1.5)   curve c1 (4.5)
    bottom row (y = -2): points p0 (-4.5)   points p1 (-1.5)   sphere s3 (1.5)  sphere s4 (4.5)

Curves are vertical linear segments of width 0.25, points one point of width 0.5, spheres of radius 1. A sun from +x+z (45
degrees) makes round things brighter on their right side and leaves surfaces that face the camera (flat ribbons, discs) even.
Which object authors which of its own values is in OBJECT_LOCALS; the scene's render settings decide the rest.

`M09_settings_layers` also has `settings_karma.usda`, a sublayer with what the Karma Render Settings LOP of Houdini 22 authors
by default (captured from a `karmarendersettings` node) plus a few changed values; the scene's own layer edits that prim."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")

HEAD = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 1
    endTimeCode = 1{sublayers}
)
'''

LIGHTS = '''    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 80
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def DomeLight "dome"
    {
        float inputs:intensity = 0.2
    }
    def DistantLight "sun"
    {
        float inputs:intensity = 15000
        float inputs:angle = 1
        double3 xformOp:rotateXYZ = (0, 45, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }
'''


def constant(decl):
    return f'        {decl} (interpolation = "constant")\n'


def sphere(name, x, y, local):
    return f'''    def Sphere "{name}"
    {{
        double radius = 1
        double3 xformOp:translate = ({x}, {y}, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
{local}    }}
'''


def curve(name, x, y, local):
    return f'''    def BasisCurves "{name}"
    {{
        uniform token type = "linear"
        int[] curveVertexCounts = [2]
        point3f[] points = [({x}, {y - 1}, 0), ({x}, {y + 1}, 0)]
        float[] widths = [0.25] (interpolation = "constant")
{local}    }}
'''


def points(name, x, y, local):
    return f'''    def Points "{name}"
    {{
        point3f[] points = [({x}, {y}, 0)]
        float[] widths = [0.5] (interpolation = "constant")
{local}    }}
'''


def world(locals_):
    """The eight objects with their own values (a dict of object name -> list of attribute declarations)."""
    loc = {n: "".join(constant(d) for d in locals_.get(n, [])) for n in ("s0", "s1", "c0", "c1", "p0", "p1", "s3", "s4")}
    return ('def Xform "World"\n{\n' + LIGHTS +
            sphere("s0", -4.5, 2, loc["s0"]) + sphere("s1", -1.5, 2, loc["s1"]) +
            curve("c0", 1.5, 2, loc["c0"]) + curve("c1", 4.5, 2, loc["c1"]) +
            points("p0", -4.5, -2, loc["p0"]) + points("p1", -1.5, -2, loc["p1"]) +
            sphere("s3", 1.5, -2, loc["s3"]) + sphere("s4", 4.5, -2, loc["s4"]) + "}\n")


def render(settings_lines, extra_prims=""):
    lines = "".join(f"        {line}\n" for line in settings_lines)
    return f'''def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 128)
        rel products = </Render/product>
        int karma:global:pathtracedsamples = 32
        int cycles:samples = 32
{lines}    }}
{extra_prims}    def RenderProduct "product"
    {{
        rel orderedVars = [</Render/C>]
    }}
    def RenderVar "C" (
        prepend apiSchemas = ["KarmaRenderVarAPI", "HuskRenderVarAPI"]
    )
    {{
        uniform string sourceName = "C.*[LO]"
        uniform token sourceType = "lpe"
        uniform token dataType = "color4f"
        token driver:parameters:aov:format = "color4h"
        string driver:parameters:aov:name = "C"
    }}
}}
'''


HOLD0 = "int primvars:karma:object:holdoutmode = 0"


def overrideobject():
    """Fallbacks and overrides in one image. The settings (as the Render Settings LOP authors them: menus as label tokens):
    holdout Matte, width scale 3, flat ribbons, discs, render visibility -primary; overrideobject `*,^holdoutmode`.
    s0 has nothing of its own: a matte (the fallback). Every other object authors holdout 0, which wins (not overridden).
    c1 and p1 author width scale 1, round curves and spheres, which the override replaces: they render like c0 and p0.
    s3 authors nothing else: Karma ignores render visibility in the settings, so it stays visible. s4 authors -primary itself,
    which the pattern `*` resets (it matches Karma's internal rendermask). Values measured with Karma 22 are in check.py."""
    locs = {"s0": [], "s1": [HOLD0], "c0": [HOLD0], "p0": [HOLD0], "s3": [HOLD0],
            "c1": [HOLD0, "float primvars:karma:object:width_scale = 1", "int primvars:karma:object:curve_style = 1"],
            "p1": [HOLD0, "float primvars:karma:object:width_scale = 1", "int primvars:karma:object:point_style = 1"],
            "s4": [HOLD0, 'string primvars:karma:object:rendervisibility = "-primary"']}
    settings = ['token karma:object:holdoutmode = "Matte"', "float karma:object:width_scale = 3",
                'token karma:object:curve_style = "Flat Ribbons"', 'token karma:object:point_style = "Discs"',
                'string karma:object:rendervisibility = "-primary"', 'string karma:global:overrideobject = "*,^holdoutmode"']
    return HEAD.format(sublayers="") + world(locs) + render(settings), {}


# What the Karma Render Settings LOP (Houdini 22, karmarendersettings) authors on the RenderSettings prim by default
KARMA_LOP_DEFAULTS = '''        token karma:object:blurstyle = "Rotation Blur"
        bool karma:object:causticsenable = 0
        float karma:object:causticsroughnessclamp = 0.2
        token karma:object:cull_backface = "Off"
        int karma:object:curve_basis = 0
        token karma:object:curve_style = "Rounded Curves"
        float karma:object:diffuselimit = 1
        float karma:object:diffusequality = 1
        int karma:object:geosamples = 2
        int karma:object:instance_samples = 2
        token karma:object:instance_vblur = "No Velocity Blur"
        bool karma:object:mblur = 1
        token karma:object:point_style = "Spheres"
        float karma:object:reflectlimit = 4
        float karma:object:reflectquality = 1
        float karma:object:refractlimit = 4
        float karma:object:refractquality = 1
        bool karma:object:samplesfromstage = 1
        float karma:object:ssslimit = 1
        float karma:object:sssquality = 1
        string karma:object:truedisplace = "True Displacement"
        int karma:object:varianceaa_maxsamples = 9
        int karma:object:varianceaa_minsamples = 1
        float karma:object:varianceaa_thresh = 0.01
        token karma:object:vblur = "No Velocity Blur"
        float karma:object:volumelimit = 0
        float karma:object:volumequality = 1
        float karma:object:volumesteprate = 0.25
        float karma:object:volumevblurscale = 1
        int karma:object:xformsamples = 2
'''


def settings_layers():
    """The RenderSettings prim composed from two layers, and a second RenderSettings prim that is not the stage's.
    Sublayer (weaker): the Karma Render Settings LOP defaults, plus holdout Matte, width scale 3 and overrideobject `*`.
    Scene layer (stronger): overrideobject `width_scale` and point style Discs. Result: holdout is a fallback again (s0 a matte,
    s1 with its own 1 also a matte, every other object with its own 0 visible), every curve 3 times as wide (c1's own 1 is
    overridden), p0 a disc (fallback) and p1 a sphere (its own 1, no override). /Render/other (holdout Matte, override `*`,
    width scale 0.5) is not the stage's render settings and changes nothing. Values measured with Karma 22 are in check.py."""
    locs = {"s0": [], "s1": ["int primvars:karma:object:holdoutmode = 1"], "c0": [HOLD0], "p0": [HOLD0], "s3": [HOLD0],
            "c1": [HOLD0, "float primvars:karma:object:width_scale = 1"],
            "p1": [HOLD0, "int primvars:karma:object:point_style = 1"],
            "s4": [HOLD0, 'string primvars:karma:object:rendervisibility = "-primary"']}
    other = '''    def RenderSettings "other"
    {
        rel camera = </World/cam>
        int2 resolution = (192, 128)
        rel products = </Render/product>
        token karma:object:holdoutmode = "Matte"
        float karma:object:width_scale = 0.5
        string karma:global:overrideobject = "*"
    }
'''
    scene = HEAD.format(sublayers='\n    subLayers = [@./settings_karma.usda@]') + world(locs) + render(
        ['string karma:global:overrideobject = "width_scale"', 'token karma:object:point_style = "Discs"'], other)
    base = '''#usda 1.0
(
    doc = "The RenderSettings prim as the Karma Render Settings LOP of Houdini 22 authors it by default, plus holdout Matte, width scale 3 and overrideobject *"
)
over "Render"
{
    over "settings"
    {
''' + KARMA_LOP_DEFAULTS + '''        token karma:object:holdoutmode = "Matte"
        float karma:object:width_scale = 3
        string karma:global:overrideobject = "*"
    }
}
'''
    return scene, {"settings_karma.usda": base}


def karma_procedural():
    """The Karma Procedural LOP (deprecated, still rendered by Karma 22): a Points prim whose vertex primvar karma_procedural
    asks for a sphere of `radius` (default 1) and colour `color` on each point. grey: three points of radius 1, 1.5 and 0.5 in
    one prim, the same grey on each (Karma 22 reads point i's colour at float i of the array, not 3 i, so only a colour with equal
    components survives on points after the first); red and blue: one point each (radius 0.75 and the default 1). The other
    types (file, vdbiso) are in M09_karma_procedural_file. Values measured with Karma 22 are in check.py."""
    def proc(name, pts, colors, radii=None):
        n = len(pts)
        r = f"            float[] primvars:radius = {radii} (interpolation = \"vertex\")\n" if radii else ""
        return f'''    def Xform "{name}" (
        kind = "component"
    )
    {{
        def Points "points_0"
        {{
            point3f[] points = {pts}
            float3[] primvars:color = {colors} (interpolation = "vertex")
            string[] primvars:filename = {["" for _ in range(n)]} (interpolation = "vertex")
            string[] primvars:karma_procedural = {["sphere" for _ in range(n)]} (interpolation = "vertex")
{r}        }}
    }}
'''.replace("'", '"')
    body = (proc("grey", [(-4, 1.5, 0), (0, 1.5, 0), (4, -1.5, 0)], [(0.8, 0.8, 0.8)] * 3, [1, 1.5, 0.5]) +
            proc("red", [(-2, -2, 0)], [(1, 0, 0)], [0.75]) + proc("blue", [(4, 2, 0)], [(0, 0, 1)]))
    scene = HEAD.format(sublayers="") + 'def Xform "World"\n{\n' + LIGHTS + body + "}\n" + render([])
    return scene, {}


def smoothp():
    """Fix Shadow Terminator (`karma:object:smoothp`, on by default). Two coarse spheres (6 x 4 quads, radius 2.4, wound
    outwards, smooth vertex normals) at x = -3, z = 4 and x = 3, z = -4 (apart, so neither shadows nor lights the other) under a
    sun from (0.72, 0.34, 0.60) and no other light. The render settings make smoothp 0 the
    fallback: the left sphere takes it and its shadow rays leave the flat faces, so the faces past the terminator cut black
    wedges into the smooth shading; the right sphere authors smoothp 1 and its terminator stays smooth. Values measured with
    Karma 22 are in check.py."""
    import math
    nu, nv, r = 6, 4, 2.4

    def mesh(name, x, z, local):
        pts, nrm, fvi = [], [], []
        for j in range(nv + 1):
            th = math.pi * j / nv
            for i in range(nu):
                ph = 2 * math.pi * i / nu
                n = (math.sin(th) * math.cos(ph), math.cos(th), math.sin(th) * math.sin(ph))
                nrm.append(n)
                pts.append((x + r * n[0], r * n[1], z + r * n[2]))
        for j in range(nv):
            for i in range(nu):
                a, b = j * nu + i, j * nu + (i + 1) % nu
                fvi += [a, b, b + nu, a + nu]
        f = lambda vs: "[" + ", ".join("(%.5f, %.5f, %.5f)" % v for v in vs) + "]"
        return f'''    def Mesh "{name}"
    {{
        uniform token subdivisionScheme = "none"
        int[] faceVertexCounts = {[4] * (nu * nv)}
        int[] faceVertexIndices = {fvi}
        point3f[] points = {f(pts)}
        normal3f[] normals = {f(nrm)} (interpolation = "vertex")
{local}    }}
'''
    lights = LIGHTS.replace("float inputs:intensity = 0.2", "float inputs:intensity = 0").replace(
        "double3 xformOp:rotateXYZ = (0, 45, 0)", "double3 xformOp:rotateXYZ = (-20, 50, 0)")
    body = mesh("fallback", -3, 4, "") + mesh("own", 3, -4, constant("bool primvars:karma:object:smoothp = 1"))
    scene = HEAD.format(sublayers="") + 'def Xform "World"\n{\n' + lights + body + "}\n" + render(
        ["bool karma:object:smoothp = 0"])
    return scene, {}


SCENES = {"M09_overrideobject": overrideobject, "M09_settings_layers": settings_layers, "M09_karma_procedural": karma_procedural,
          "M09_smoothp": smoothp}

if __name__ == "__main__":
    for name in sys.argv[1:] or SCENES:
        text, extra = SCENES[name]()
        folder = os.path.join(ROOT, name)
        os.makedirs(folder, exist_ok=True)
        comment = " ".join(SCENES[name].__doc__.split())
        text = text.replace("def Xform \"World\"\n{\n", f"def Xform \"World\"\n{{\n    # {comment}\n", 1)
        with open(os.path.join(folder, "scene.usda"), "w") as f:
            f.write(text)
        for file, body in extra.items():
            with open(os.path.join(folder, file), "w") as f:
                f.write(body)
        print("wrote", folder)
