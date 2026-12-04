#!/usr/bin/env hython
"""Writes tests/scenes/M04_geom_subsets_large/scene.usda and grid.usdc: a 32 x 32 quad grid (1024 faces) whose
left half is a GeomSubset bound to a red material and whose right half one bound to a green one. The grid is a
crate file (.usdc) on purpose: only crate data is unpacked into new arrays on every read, so only then does
Houdini 22's GetMeshTopology hand the delegate a topology that owns its subsets' index arrays (2 KB each,
large enough for tests/run_fenced.sh, which fences blocks of 1024 bytes or more) and the delegate reading a
destroyed topology in HdHouCyclesMesh::Sync faults. Usage: hython tools/make_geom_subsets_large_scene.py"""
import os

N = 32
W, H = 4.0, 2.0
pts = [(-W / 2 + W * i / N, -H / 2 + H * j / N, 0) for j in range(N + 1) for i in range(N + 1)]
faces = [(j * (N + 1) + i, j * (N + 1) + i + 1, (j + 1) * (N + 1) + i + 1, (j + 1) * (N + 1) + i)
         for j in range(N) for i in range(N)]
left = [j * N + i for j in range(N) for i in range(N // 2)]
right = [j * N + i for j in range(N) for i in range(N // 2, N)]

def arr(a):
    return "[" + ", ".join(str(v) for v in a) + "]"

def material(name, colour):
    return f'''        def Material "{name}"
        {{
            token outputs:surface.connect = </grid/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = {colour}
                float inputs:roughness = 1
                token outputs:surface
            }}
        }}
'''

def subset(name, indices, mat):
    return f'''        def GeomSubset "{name}" (
            prepend apiSchemas = ["MaterialBindingAPI"]
        )
        {{
            uniform token elementType = "face"
            uniform token familyName = "materialBind"
            int[] indices = {arr(indices)}
            rel material:binding = </grid/Materials/{mat}>
        }}
'''

usda = f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Face subsets of 512 faces on a 32 x 32 grid read from a crate file (grid.usdc): left half red, right half green; regression of a heap corruption in husk 22 (tools/make_geom_subsets_large_scene.py)
def Xform "World"
{{
    def DomeLight "ambient"
    {{
        float inputs:intensity = 0.5
    }}

    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {W:g}
        float verticalAperture = {H:g}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def "grid" (
        references = @./grid.usdc@
    )
    {{
    }}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (128, 64)
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "M04_geom_subsets_large.exr"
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
grid = f'''#usda 1.0
(
    defaultPrim = "grid"
)

def Xform "grid"
{{
    def Scope "Materials"
    {{
{material("red", "(1, 0, 0)")}{material("green", "(0, 1, 0)")}    }}

    def Mesh "mesh" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = {arr([4] * len(faces))}
        int[] faceVertexIndices = {arr([v for f in faces for v in f])}
        point3f[] points = [{", ".join("(%g, %g, 0)" % (x, y) for x, y, _ in pts)}]
        uniform token subdivisionScheme = "none"
{subset("left", left, "red")}
{subset("right", right, "green")}    }}
}}
'''
scene = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", "M04_geom_subsets_large")
open(os.path.join(scene, "scene.usda"), "w").write(usda)
from pxr import Sdf
layer = Sdf.Layer.CreateAnonymous(".usda")
layer.ImportFromString(grid)
layer.Export(os.path.join(scene, "grid.usdc"))
