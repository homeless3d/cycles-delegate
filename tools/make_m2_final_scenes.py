#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Writes the scene.usda of the last M2 scenes: M02_uv_rule (faceVaryingLinearInterpolation of subdivision surfaces), M02_mesh_st
(the `st` of a mesh with none) and M02_nurbs_displaycolor (displayColor per control point).
Usage: tools/make_m2_final_scenes.py   (from anywhere; writes into tests/scenes/M02_*)"""
import math
import os
import shutil

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

RAMP_MATERIAL = '''    def Material "ramp"
    {
        token outputs:surface.connect = </World/ramp/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:specularColor = (0, 0, 0)
            int inputs:useSpecularWorkflow = 1
            color3f inputs:emissiveColor.connect = </World/ramp/tex.outputs:rgb>
            float inputs:roughness = 1
            token outputs:surface
        }
        def Shader "tex"
        {
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @ramp.exr@
            token inputs:sourceColorSpace = "raw"
            float2 inputs:st.connect = </World/ramp/reader.outputs:result>
            token inputs:wrapS = "clamp"
            token inputs:wrapT = "clamp"
            float3 outputs:rgb
        }
        def Shader "reader"
        {
            uniform token info:id = "UsdPrimvarReader_float2"
            string inputs:varname = "st"
            float2 outputs:result
        }
    }
'''


def vec(values, fmt="%g"):
    return "[" + ", ".join("(" + ", ".join(fmt % c for c in v) + ")" for v in values) + "]"


HEADER = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# {comment}
def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {width}
        float verticalAperture = 60
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
    def DomeLight "ambient"
    {{
        float inputs:intensity = {dome}
    }}

'''

FOOTER = '''}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({w}, 96)
        rel products = </Render/product>
        int cycles:samples = {samples}
        bool cycles:adaptive_sampling = 0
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
'''


def write(name, text, ramp=False):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(text)
    if ramp:
        shutil.copy(os.path.join(ROOT, "M02_nurbs_st", "ramp.exr"), os.path.join(d, "ramp.exr"))


def mesh(name, counts, indices, points, extra="", scheme="none"):
    return f'''        def Mesh "{name}"
        {{
            int[] faceVertexCounts = {counts}
            int[] faceVertexIndices = {indices}
            point3f[] points = {vec(points)}
            uniform token subdivisionScheme = "{scheme}"
{extra}        }}
'''


def mesh_st():
    """Meshes with no `st` under a material that reads it: Karma 22 gives each face its own 0..1 square."""
    text = HEADER.format(comment="The `st` of a mesh with none. Karma 22 (and so the delegate) gives every face the parametric coordinates of the face, a 0..1 square on a quad, "
                         "whatever the points say. Left to right: a quad 2 x 4, two quads side by side, a triangle, a quad with a `uv` primvar but no `st`, a Catmull-Clark plane of 2 x 2 faces. "
                         "The texture writes s in red and t in green and is emitted, so the pixel is the st. 16 px/unit, 224 x 96.", width=140, dome=0) + RAMP_MATERIAL + '''
    def Xform "meshes" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/ramp>
'''
    text += mesh("quad", [4], [0, 1, 2, 3], [(-6.5, -2, 0), (-4.5, -2, 0), (-4.5, 2, 0), (-6.5, 2, 0)])
    text += mesh("two_quads", [4, 4], [0, 1, 4, 3, 1, 2, 5, 4], [(-4, -2, 0), (-3, -2, 0), (-2, -2, 0), (-4, 2, 0), (-3, 2, 0), (-2, 2, 0)])
    text += mesh("triangle", [3], [0, 1, 2], [(-1.5, -2, 0), (0.5, -2, 0), (-1.5, 2, 0)])
    text += mesh("uv_only", [4], [0, 1, 2, 3], [(1, -2, 0), (3, -2, 0), (3, 2, 0), (1, 2, 0)],
                 extra='            texCoord2f[] primvars:uv = [(0, 0), (1, 0), (1, 1), (0, 1)] (interpolation = "vertex")\n')
    text += mesh("subd", [4, 4, 4, 4], [0, 1, 4, 3, 1, 2, 5, 4, 3, 4, 7, 6, 4, 5, 8, 7],
                 [(3.5 + 1 * i, -1 + 1 * j, 0) for j in range(3) for i in range(3)], scheme="catmullClark")
    text += "    }\n" + FOOTER.format(w=224, samples=16, name="M02_mesh_st")
    write("M02_mesh_st", text, ramp=True)


def nurbs_displaycolor():
    """displayColor per control point of NURBS patches (Karma draws a patch as its control mesh)."""
    text = HEADER.format(comment="displayColor per control point of a NurbsPatch. Left to right: an order 2 patch of 2 x 3 control points with four different corner colours "
                         "(Karma draws the control mesh, which for order 2 is the surface), a bicubic Bezier patch whose colour is linear in x and y, and a patch with a constant colour. "
                         "Ambient light of 0.5. 16 px/unit, 192 x 96.", width=120, dome=0.5)
    text += '''    def Xform "patches"
    {
        def NurbsPatch "bilinear"
        {
            int uVertexCount = 2
            int vVertexCount = 3
            int uOrder = 2
            int vOrder = 2
            double[] uKnots = [0, 0, 1, 1]
            double[] vKnots = [0, 0, 1, 2, 2]
            point3f[] points = [(-5.5, -2, 0), (-3.5, -2, 0), (-5.5, 0, 0), (-3.5, 0, 0), (-5.5, 2, 0), (-3.5, 2, 0)]
            color3f[] primvars:displayColor = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1)] (interpolation = "vertex")
        }
        def NurbsPatch "bicubic"
        {
            int uVertexCount = 4
            int vVertexCount = 4
            int uOrder = 4
            int vOrder = 4
            double[] uKnots = [0, 0, 0, 0, 1, 1, 1, 1]
            double[] vKnots = [0, 0, 0, 0, 1, 1, 1, 1]
            point3f[] points = [(-2.5, -2, 0), (-1.5, -2, 0), (-0.5, -2, 0), (0.5, -2, 0),
                                (-2.5, -0.667, 0), (-1.5, -0.667, 0), (-0.5, -0.667, 0), (0.5, -0.667, 0),
                                (-2.5, 0.667, 0), (-1.5, 0.667, 0), (-0.5, 0.667, 0), (0.5, 0.667, 0),
                                (-2.5, 2, 0), (-1.5, 2, 0), (-0.5, 2, 0), (0.5, 2, 0)]
            color3f[] primvars:displayColor = [(0, 0, 0), (0.333, 0, 0), (0.667, 0, 0), (1, 0, 0),
                                               (0, 0.333, 0), (0.333, 0.333, 0), (0.667, 0.333, 0), (1, 0.333, 0),
                                               (0, 0.667, 0), (0.333, 0.667, 0), (0.667, 0.667, 0), (1, 0.667, 0),
                                               (0, 1, 0), (0.333, 1, 0), (0.667, 1, 0), (1, 1, 0)] (interpolation = "vertex")
        }
        def NurbsPatch "constant"
        {
            int uVertexCount = 2
            int vVertexCount = 3
            int uOrder = 2
            int vOrder = 2
            double[] uKnots = [0, 0, 1, 1]
            double[] vKnots = [0, 0, 1, 2, 2]
            point3f[] points = [(3, -2, 0), (5, -2, 0), (3, 0, 0), (5, 0, 0), (3, 2, 0), (5, 2, 0)]
            color3f[] primvars:displayColor = [(0.2, 0.6, 1)] (interpolation = "constant")
        }
    }
'''
    text += FOOTER.format(w=192, samples=16, name="M02_nurbs_displaycolor")
    write("M02_nurbs_displaycolor", text)


def uv_rule():
    """Six 4x4 subdivided planes, one per faceVaryingLinearInterpolation rule, whose uv layout is not affine."""
    rules = ["none", "cornersOnly", "cornersPlus1", "cornersPlus2", "boundaries", "all"]
    n = 4
    counts, indices = [], []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            counts.append(4)
            indices += [a, a + 1, a + n + 2, a + n + 1]
    uvs = []
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = i / n, j / n
            uvs.append((x + 0.1 * math.sin(math.pi * x) * math.sin(2 * math.pi * y), y + 0.1 * math.sin(2 * math.pi * x) * math.sin(math.pi * y)))
    corner_uvs = [uvs[v] for v in indices]
    out = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# faceVaryingLinearInterpolation of Catmull-Clark meshes: how the uv are interpolated at the boundaries of their island. Six 4x4
# planes, one per rule (none, cornersOnly, cornersPlus1, cornersPlus2, boundaries, all), each with the same uv layout, warped
# inside so that smoothing the uv is not the same as interpolating them linearly. The texture writes s in red and t in
# green and is emitted, so the pixel is the st. 40 px/unit, 576x384.
def Xform "World"
{
    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 144
        float verticalAperture = 96
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }

''' + RAMP_MATERIAL + '''
    def Xform "planes" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/ramp>
'''
    for k, rule in enumerate(rules):
        cx, cy = (k % 3 - 1) * 4.5, (0.5 - k // 3) * 4.5
        points = [(cx + (i / n - 0.5) * 4, cy + (j / n - 0.5) * 4, 0) for j in range(n + 1) for i in range(n + 1)]
        out += f'''
        def Mesh "{rule}"
        {{
            int[] faceVertexCounts = {counts}
            int[] faceVertexIndices = {indices}
            point3f[] points = {vec(points)}
            uniform token subdivisionScheme = "catmullClark"
            uniform token faceVaryingLinearInterpolation = "{rule}"
            texCoord2f[] primvars:st = {vec(corner_uvs, "%.6f")} (
                interpolation = "faceVarying"
            )
        }}
'''
    out += '''    }
    def DomeLight "light"
    {
        float inputs:intensity = 0
    }
}

def Scope "Render"
{
    def RenderSettings "settings"
    {
        rel camera = </World/cam>
        int2 resolution = (576, 384)
        rel products = </Render/product>
        int cycles:samples = 16
        bool cycles:adaptive_sampling = 0
    }
    def RenderProduct "product"
    {
        token productName = "M02_uv_rule.exr"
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
'''
    d = os.path.join(ROOT, "M02_uv_rule")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(out)
    shutil.copy(os.path.join(ROOT, "M02_nurbs_st", "ramp.exr"), os.path.join(d, "ramp.exr"))


if __name__ == "__main__":
    uv_rule()
    mesh_st()
    nurbs_displaycolor()
