#!/usr/bin/env python3
"""Writes the scene.usda of the M07 scenes added to close the M7 gaps (the check.py files are hand written).
Usage: python3 tools/make_m7_gap_scenes.py [scene ...]

  M07_aov_camera   utility AOVs of Karma that depend on the camera or the geometry (P_camera, N_camera, Ng,
                   facing ratios, element, instance id, hit distance, ray origin / direction, CPU time)
  M07_aov_velocity the velocity AOV (move of the object over the shutter)
  M07_denoise_aov  a render var that opts out of denoising (driver:parameters:aov:cycles:denoise 0)
  M07_lpe_modes    light path expressions that need more than one Cycles pass: visible lights, sss, coat,
                   closures per light group, unoccluded / shadow
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m7_scene import render_var  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")


def material(name, body):
    return f'''        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
{body}                token outputs:out
            }}
        }}
'''


def product(name, variables, settings):
    paths = ", ".join(f"</Render/{v[0]}>" for v in variables)
    out = f'''def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (64, 64)
        rel products = </Render/product>
{settings}    }}

    def RenderProduct "product"
    {{
        token productName = "{name}.exr"
        rel orderedVars = [{paths}]
    }}
'''
    for n, data_type, precision, source_type, source_name in variables:
        out += render_var(n, data_type, precision, source_type, source_name)
    return out + "}\n"


# ---------------------------------------------------------------------------------------------------------------
# M07_aov_camera: perspective camera at z = 12 looking down -z, 36 mm film and lens (5.33 px per unit on z = 0)
CAMERA_VARS = [
    ("C", "color4f", "color4h", "lpe", "C.*[LO]"),
    ("P", "point3f", "point3f", "raw", "ray:hitP"),
    ("P_camera", "point3f", "point3f", "raw", "ray:hitP_camera"),
    ("N", "normal3f", "normal3f", "raw", "ray:hitN"),
    ("Ng", "normal3f", "normal3f", "raw", "ray:hitNg"),
    ("N_camera", "normal3f", "normal3f", "raw", "ray:hitN_camera"),
    ("Ng_camera", "normal3f", "normal3f", "raw", "ray:hitNg_camera"),
    ("Facingratio_N", "float", "float", "raw", "ray:hitN_facingratio"),
    ("Facingratio_Ng", "float", "float", "raw", "ray:hitNg_facingratio"),
    ("element", "int", "float", "raw", "ray:element"),
    ("primid", "int", "float", "raw", "ray:primid"),
    ("hdinst", "int", "float", "raw", "ray:hdinst"),
    ("hdprim", "int", "float", "raw", "ray:hdprim"),
    ("hitdist", "float", "float", "raw", "ray:hitdist"),
    ("rayorigin", "point3f", "point3f", "raw", "ray:origin"),
    ("raydirection", "vector3f", "vector3f", "raw", "ray:direction"),
    ("cputime", "float", "float", "intrinsic", "stat:cputime"),
]


def aov_camera():
    out = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Karma's utility AOVs that depend on the camera or the geometry, on one scene (values measured with Karma 21 and 22):
# a sphere, a tilted quad whose normal is forced to +z (N differs from Ng), a mesh of four quads (element 0..3),
# an instancer with three instances (instance 0..2) and a quad moving 1 unit per frame.
def Xform "World"
{
    def Camera "cam"
    {
        float horizontalAperture = 36
        float verticalAperture = 36
        float focalLength = 36
        float2 clippingRange = (0.1, 1000)
        double3 xformOp:translate = (0, 0, 12)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def Scope "Materials"
    {
        def Material "grey"
        {
            token outputs:surface.connect = </World/Materials/grey/surf.outputs:surface>
            def Shader "surf"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.5, 0.5, 0.5)
                float inputs:roughness = 1
                token outputs:surface
            }
        }
    }
    def Sphere "ball" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        double radius = 1.5
        double3 xformOp:translate = (-3.5, 3, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/Materials/grey>
    }
    def Mesh "tilt" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(1, 1.5, -1), (5, 1.5, 1), (5, 4.5, 1), (1, 4.5, -1)]
        normal3f[] normals = [(0, 0, 1), (0, 0, 1), (0, 0, 1), (0, 0, 1)] (interpolation = "vertex")
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
    }
    def Mesh "row" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4, 4, 4, 4]
        int[] faceVertexIndices = [0, 1, 6, 5, 1, 2, 7, 6, 2, 3, 8, 7, 3, 4, 9, 8]
        point3f[] points = [(-4, -0.5, 0), (-2, -0.5, 0), (0, -0.5, 0), (2, -0.5, 0), (4, -0.5, 0),
                            (-4, 1.0, 0), (-2, 1.0, 0), (0, 1.0, 0), (2, 1.0, 0), (4, 1.0, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
    }
    def PointInstancer "inst"
    {
        rel prototypes = [</World/inst/Protos/q>]
        int[] protoIndices = [0, 0, 0]
        point3f[] positions = [(-4.5, -4, 0), (-2.5, -4, 0), (-0.5, -4, 0)]
        def Scope "Protos"
        {
            def Mesh "q" (prepend apiSchemas = ["MaterialBindingAPI"])
            {
                int[] faceVertexCounts = [4]
                int[] faceVertexIndices = [0, 1, 2, 3]
                point3f[] points = [(-0.8, -0.8, 0), (0.8, -0.8, 0), (0.8, 0.8, 0), (-0.8, 0.8, 0)]
                uniform token subdivisionScheme = "none"
                rel material:binding = </World/Materials/grey>
            }
        }
    }
    def Mesh "other" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(1, -4.8, 0), (3, -4.8, 0), (3, -3.2, 0), (1, -3.2, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
    }
    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    return out + product("M07_aov_camera", CAMERA_VARS, "        int karma:global:randomseed = 1\n        int cycles:samples = 16\n        bool cycles:adaptive_sampling = 0\n")


# ---------------------------------------------------------------------------------------------------------------
# M07_lpe_modes: orthographic, 24 units across (2.67 px per unit), floor at z = 0
LPE_VARS = [(n, "color4f" if n == "C" else "color3f", "color4h" if n == "C" else "color3h", "lpe", s) for n, s in [
    ("C", "C.*[LO]"), ("unocc", "unoccluded;C.*[LO]"), ("shadow", "shadow;C.*[LO]"),
    ("dd", "C<RD>L"), ("un_dd", "unoccluded;C<RD>L"), ("sh_dd", "shadow;C<RD>L"),
    ("id", "C<RD>.+L"), ("un_id", "unoccluded;C<RD>.+L"), ("sh_id", "shadow;C<RD>.+L"),
    ("cl", "CL"), ("sss", "C<TD>.*L"), ("coat", "C<...'coat'>.*L"),
    ("key_dd", "C<RD><L.'key'>"), ("fill_dd", "C<RD><L.'fill'>"), ("key_all", "C.*<L.'key'>"),
    ("emit", "C.*O"),
]]


def lpe_modes():
    out = f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Light path expressions of Karma's Standard AOVs that Cycles has no single pass for. A grey floor, a red ball that
# casts a shadow from the key light (a sphere light tagged `key`), a subsurface sphere, a coated sphere, a visible
# rect light and a dome, both tagged `fill`. Karma 21 and 22 gave the values in check.py (means over boxes).
def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 240
        float verticalAperture = 240
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
    def Scope "Materials"
    {{
{material("floor", "                color3f inputs:base_color = (0.5, 0.5, 0.5)\n                float inputs:specular = 0\n")}
{material("ball", "                color3f inputs:base_color = (0.7, 0.2, 0.2)\n                float inputs:specular = 0\n")}
{material("sss", "                color3f inputs:base_color = (0.8, 0.4, 0.3)\n                float inputs:subsurface = 1\n                color3f inputs:subsurface_color = (0.8, 0.4, 0.3)\n                color3f inputs:subsurface_radius = (1, 0.4, 0.2)\n                float inputs:subsurface_scale = 0.6\n                float inputs:specular = 0\n")}
{material("coated", "                color3f inputs:base_color = (0.6, 0.1, 0.1)\n                float inputs:coat = 1\n                float inputs:coat_roughness = 0.1\n")}
    }}
    def Mesh "floor" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-12, -12, 0), (12, -12, 0), (12, 12, 0), (-12, 12, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/floor>
    }}
    def Sphere "occluder" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        double radius = 2
        double3 xformOp:translate = (-3, 3, 3)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/Materials/ball>
    }}
    def Sphere "sss" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        double radius = 1.5
        double3 xformOp:translate = (4, -4, 1.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/Materials/sss>
    }}
    def Sphere "coated" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        double radius = 1.5
        double3 xformOp:translate = (-4, -5, 1.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/Materials/coated>
    }}
    def SphereLight "key"
    {{
        float inputs:intensity = 2000
        float inputs:radius = 0.4
        string inputs:karma:light:lpetag = "key"
        double3 xformOp:translate = (7, 7, 10)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
    def RectLight "visible"
    {{
        float inputs:intensity = 8
        bool inputs:karma:light:renderlightgeo = 1
        float inputs:width = 2
        float inputs:height = 2
        string inputs:karma:light:lpetag = "fill"
        double3 xformOp:translate = (8, 8, 2)
        float xformOp:rotateX = 180
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateX"]
    }}
    def DomeLight "dome"
    {{
        float inputs:intensity = 0.15
        string inputs:karma:light:lpetag = "fill"
    }}
}}

'''
    return out + product("M07_lpe_modes", LPE_VARS,
                         "        int karma:global:randomseed = 1\n        int karma:global:samplesperpixel = 256\n"
                         "        int cycles:samples = 256\n        bool cycles:adaptive_sampling = 0\n")


def denoise_aov():
    """M07_denoise with denoising on and a second var of the diffuse light that opts out of it."""
    src = open(os.path.join(ROOT, "M07_denoise", "scene.usda")).read()
    src = src.replace("M07_denoise.exr", "M07_denoise_aov.exr")
    src = src.replace("bool cycles:adaptive_sampling = 0\n", "bool cycles:adaptive_sampling = 0\n        bool cycles:denoise = 1\n", 1)
    src = src.replace("</Render/N>]", "</Render/N>, </Render/diffuse>]", 1)
    return src.rstrip()[:-1] + render_var("diffuse", "color3f", "color3f", "lpe", "C<RD>.*L",
                                           extra="        custom bool driver:parameters:aov:cycles:denoise = 0\n") + "}\n"


VELOCITY_VARS = [
    ("C", "color4f", "color4h", "lpe", "C.*[LO]"),
    ("velocity", "vector3f", "vector3f", "raw", "ray:velocity"),
]


def aov_velocity():
    out = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 2
    endTimeCode = 2
    timeCodesPerSecond = 24
)

# A 4 x 4 quad slides 1 unit per frame along +x (stage samples at frames 1, 2 and 3, rendered at frame 2) and a second one
# stands still, a third one turns 10 degrees per frame about the origin, and two more deform (their right edge moves), one of them scaled by 2 by its transform, one a subdivision surface. The shutter reaches a quarter of a frame either side: Karma's `velocity` is the move over the shutter, 0.5.
def Xform "World"
{
    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 160
        float verticalAperture = 160
        float focalLength = 50
        double shutter:open = -0.25
        double shutter:close = 0.25
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def Scope "Materials"
    {
        def Material "grey"
        {
            token outputs:surface.connect = </World/Materials/grey/surf.outputs:surface>
            def Shader "surf"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.5, 0.5, 0.5)
                float inputs:roughness = 1
                token outputs:surface
            }
        }
    }
    def Mesh "slider" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-6, 1, 0), (-2, 1, 0), (-2, 5, 0), (-6, 5, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
        double3 xformOp:translate.timeSamples = {1: (0, 0, 0), 2: (1, 0, 0), 3: (2, 0, 0)}
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def Mesh "spinner" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(2, 2, 0), (6, 2, 0), (6, 6, 0), (2, 6, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
        float xformOp:rotateZ.timeSamples = {1: 0, 2: 10, 3: 20}
        uniform token[] xformOpOrder = ["xformOp:rotateZ"]
    }
    def Mesh "stretch" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points.timeSamples = {
            1: [(-3, -2.5, 0), (-1.5, -2.5, 0), (-1.5, -0.5, 0), (-3, -0.5, 0)],
            2: [(-3, -2.5, 0), (-1, -2.5, 0), (-1, -0.5, 0), (-3, -0.5, 0)],
            3: [(-3, -2.5, 0), (-0.5, -2.5, 0), (-0.5, -0.5, 0), (-3, -0.5, 0)],
        }
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
        float3 xformOp:scale = (2, 2, 2)
        uniform token[] xformOpOrder = ["xformOp:scale"]
    }
    def Mesh "stretch_subd" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points.timeSamples = {
            1: [(-1.5, -7.5, 0), (0.5, -7.5, 0), (0.5, -5.5, 0), (-1.5, -5.5, 0)],
            2: [(-1.5, -7.5, 0), (1.5, -7.5, 0), (1.5, -5.5, 0), (-1.5, -5.5, 0)],
            3: [(-1.5, -7.5, 0), (2.5, -7.5, 0), (2.5, -5.5, 0), (-1.5, -5.5, 0)],
        }
        uniform token subdivisionScheme = "catmullClark"
        rel material:binding = </World/Materials/grey>
    }
    def Mesh "still" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(2, -5, 0), (6, -5, 0), (6, -1, 0), (2, -1, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
    }
    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    return out + product("M07_aov_velocity", VELOCITY_VARS, "        int karma:global:randomseed = 1\n        int cycles:samples = 32\n        bool cycles:adaptive_sampling = 0\n")


SCENES = {"M07_aov_velocity": aov_velocity, "M07_aov_camera": aov_camera, "M07_lpe_modes": lpe_modes, "M07_denoise_aov": denoise_aov}

if __name__ == "__main__":
    for name in sys.argv[1:] or SCENES:
        os.makedirs(os.path.join(ROOT, name), exist_ok=True)
        with open(os.path.join(ROOT, name, "scene.usda"), "w") as f:
            f.write(SCENES[name]())
        print("wrote", name)
