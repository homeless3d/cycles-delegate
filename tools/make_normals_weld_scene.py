#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Writes tests/scenes/M02_normals_weld/scene.usda to stdout (face-varying normals and the welding of the Cycles mesh)."""
import math
n = 8
pts, nrm, idx, cnt = [], [], [], []
for j in range(n + 1):
    for i in range(n + 1):
        x, y = -1 + 2 * i / n, -1 + 2 * j / n
        z = 0.35 * (x * x + y * y)
        pts.append((x, y, -z))
        g = (0.7 * x, 0.7 * y, 1.0)
        l = math.sqrt(sum(c * c for c in g))
        nrm.append(tuple(c / l for c in g))
for j in range(n):
    for i in range(n):
        a = j * (n + 1) + i
        idx += [a, a + 1, a + n + 2, a + n + 1]
        cnt.append(4)
fv = [nrm[k] for k in idx]
fmt = lambda v: "[" + ", ".join("(%.6g, %.6g, %.6g)" % t for t in v) + "]"
ints = lambda v: "[" + ", ".join(str(i) for i in v) + "]"



def mesh(name, x, normals, interp, indices, orient="rightHanded"):
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/Materials/grey>
        int[] faceVertexCounts = {ints(cnt)}
        int[] faceVertexIndices = {ints(indices)}
        point3f[] points = {fmt(pts)}
        normal3f[] primvars:normals = {fmt(normals)} (interpolation = "{interp}")
        uniform token orientation = "{orient}"
        uniform token subdivisionScheme = "none"
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
'''


cube_pts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
cube_idx = [0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 2, 3, 7, 6, 1, 2, 6, 5, 0, 4, 7, 3]
face_n = [(0, 0, -1), (0, 0, 1), (0, -1, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0)]
cube_fv = [face_n[f] for f in range(6) for _ in range(4)]
print(f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Face-varying normals keep the mesh welded: Cycles has vertex normals only, and a point gets one
# vertex per distinct normal of its corners. Left to right: a curved patch with vertex normals, the same with the same normals
# face-varying, the same marked left handed (Karma reads the winding as authored, so the normals agree with it) with vertex
# normals, and a cube with one normal per face (hard edges).
# The three patches must look alike; the vertex count is a render statistic (cycles:geometry:vertices).
# Written by tools/make_normals_weld_scene.py.
def Xform "World"
{{
    def DistantLight "sun"
    {{
        float inputs:intensity = 10000
        double3 xformOp:rotateXYZ = (0, 60, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}

    def DomeLight "fill"
    {{
        float inputs:intensity = 0.1
    }}

    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 200
        float verticalAperture = 50
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def Scope "Materials"
    {{
        def Material "grey"
        {{
            token outputs:surface.connect = </World/Materials/grey/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.5, 0.5, 0.5)
                float inputs:roughness = 0.4
                token outputs:surface
            }}
        }}
    }}

{mesh("vertex", -7.5, nrm, "vertex", idx)}
{mesh("facevarying", -2.5, fv, "faceVarying", idx)}
{mesh("lefthanded", 2.5, nrm, "vertex", idx, "leftHanded")}
    def Mesh "cube" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/Materials/grey>
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = {ints(cube_idx)}
        point3f[] points = {fmt(cube_pts)}
        normal3f[] primvars:normals = {fmt(cube_fv)} (interpolation = "faceVarying")
        uniform token subdivisionScheme = "none"
        double3 xformOp:translate = (7.5, 0, 0)
        double3 xformOp:rotateXYZ = (35.264, 45, 0)
        double3 xformOp:scale = (0.8, 0.8, 0.8)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ", "xformOp:scale"]
    }}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (256, 64)
        int cycles:samples = 16
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        rel orderedVars = </Render/color>
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}''')
