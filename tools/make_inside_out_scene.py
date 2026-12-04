#!/usr/bin/env python3
"""Writes tests/scenes/M02_normals_inside_out/scene.usda: closed meshes wound inside out (the winding's face normals point in,
the authored vertex normals out) next to the same meshes wound outwards. Usage: python3 tools/make_inside_out_scene.py

Karma 22 limits a shading normal against the face normal turned towards the viewer, so an inside-out mesh seen from outside
renders like the outward one: smooth, and with the same 45 degree clamp (the cube's 54.7 degree corner normals). Left to right
at x = -4.5, -1.5, 1.5, 4.5 (48 px apart, orthographic, 16 px per unit, camera tilted 25 degrees down): sphere inside out,
sphere outwards (12 x 8 quads, radius 1.2), cube inside out, cube outwards (half size 0.85, one normal per corner along the
diagonal). A MaterialX standard_surface (diffuse 0.8) and a sun from (0.32, 0.64, 0.70)."""
import math
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", "M02_normals_inside_out")


def mesh(name, fvc, fvi, pts, nrm):
    f = lambda vs: "[" + ", ".join("(%.5f, %.5f, %.5f)" % v for v in vs) + "]"
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        uniform token subdivisionScheme = "none"
        int[] faceVertexCounts = {fvc}
        int[] faceVertexIndices = {fvi}
        point3f[] points = {f(pts)}
        normal3f[] normals = {f(nrm)} (interpolation = "vertex")
        rel material:binding = </World/mtl/grey>
    }}
'''


def sphere(name, cx, inside_out, r=1.2, nu=12, nv=8):
    pts, nrm, fvi = [], [], []
    for j in range(nv + 1):
        th = math.pi * j / nv
        for i in range(nu):
            ph = 2 * math.pi * i / nu
            n = (math.sin(th) * math.cos(ph), math.cos(th), math.sin(th) * math.sin(ph))
            nrm.append(n)
            pts.append((cx + r * n[0], r * n[1], r * n[2]))
    for j in range(nv):
        for i in range(nu):
            a, b = j * nu + i, j * nu + (i + 1) % nu
            fvi += [a, a + nu, b + nu, b] if inside_out else [a, b, b + nu, a + nu]
    return mesh(name, [4] * (nu * nv), fvi, pts, nrm)


def cube(name, cx, inside_out, s=0.85):
    corners = [(x, y, z) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
    pts = [(cx + s * x, s * y, s * z) for x, y, z in corners]
    nrm = [tuple(c / math.sqrt(3) for c in v) for v in corners]
    faces = [[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]]
    if inside_out:
        faces = [f[::-1] for f in faces]
    return mesh(name, [4] * 6, sum(faces, []), pts, nrm)


def scene():
    comment = " ".join(__doc__.split("\n\n", 1)[1].split())
    body = (sphere("sphere_inside_out", -4.5, True) + sphere("sphere", -1.5, False) +
            cube("cube_inside_out", 1.5, True) + cube("cube", 4.5, False))
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 1
    endTimeCode = 1
)
def Xform "World"
{{
    # {comment}
    def Scope "mtl"
    {{
        def Material "grey"
        {{
            token outputs:mtlx:surface.connect = </World/mtl/grey/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                color3f inputs:base_color = (0.8, 0.8, 0.8)
                float inputs:specular = 0
                token outputs:out
            }}
        }}
    }}
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 80
        double3 xformOp:rotateXYZ = (-25, 0, 0)
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ", "xformOp:translate"]
    }}
    def DistantLight "sun"
    {{
        float inputs:intensity = 15000
        float inputs:angle = 1
        double3 xformOp:rotateXYZ = (-40, 30, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}
{body}}}
def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 128)
        rel products = </Render/product>
        int karma:global:pathtracedsamples = 32
        int cycles:samples = 32
    }}
    def RenderProduct "product"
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


if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    with open(os.path.join(ROOT, "scene.usda"), "w") as f:
        f.write(scene())
    print("wrote", ROOT)
