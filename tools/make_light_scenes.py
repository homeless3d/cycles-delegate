#!/usr/bin/env python3
"""Writes the tests/scenes/M03_* scenes: a 0.5 grey diffuse plane facing +Z lit by one light.

The expected pixel values in each check.py were measured with Karma (BRAY_HdKarma, Houdini 21)
on these same scenes, so the Cycles delegate has to agree with Karma's light units.
"""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")

TEMPLATE = '''#usda 1.0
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
        float horizontalAperture = 160
        float verticalAperture = 160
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
                float inputs:roughness = 1
                float inputs:ior = 1
                token outputs:surface
            }}
        }}
    }}

    def Mesh "plane" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/grey>
    }}

{light}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (32, 32)
        rel products = </Render/product>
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

CHECK = '''# hython check: centre pixel of a 0.5 grey plane under one light. Expected values measured with
# Karma on this scene (see tools/make_light_scenes.py); Cycles must agree within {tol:.0%}.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
{body}
print("{name} OK")
'''

def light_at_z4(kind, params, extra=""):
    lines = "\n".join(f"        {p}" for p in params)
    return f'''    def {kind} "light"{extra}
    {{
{lines}
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}'''

SHAPING = ' (\n        prepend apiSchemas = ["ShapingAPI"]\n    )'

SCENES = {
    "M03_dome": ("Uniform dome light, intensity 1: radiance 1 from every direction.",
        '''    def DomeLight "light"
    {
        float inputs:intensity = 1
    }'''),
    "M03_distant": ("Distant light, intensity 10000, shining along -Z onto the plane.",
        '''    def DistantLight "light"
    {
        float inputs:intensity = 10000
    }'''),
    "M03_rect": ("1x1 rect light 4 units above the plane, intensity 100.",
        light_at_z4("RectLight", ["float inputs:intensity = 100", "float inputs:width = 1", "float inputs:height = 1"])),
    "M03_rect_normalize": ("2x1 rect light with normalize on: brightness independent of size.",
        light_at_z4("RectLight", ["float inputs:intensity = 100", "float inputs:width = 2", "float inputs:height = 1", "bool inputs:normalize = 1"])),
    "M03_disk": ("Disk light of radius 0.5, 4 units above the plane, intensity 100.",
        light_at_z4("DiskLight", ["float inputs:intensity = 100", "float inputs:radius = 0.5"])),
    "M03_sphere": ("Sphere light of radius 0.5, 4 units above the plane, intensity 100.",
        light_at_z4("SphereLight", ["float inputs:intensity = 100", "float inputs:radius = 0.5"])),
    "M03_color_exposure": ("Sphere light with a blue tint and exposure +1 (twice the intensity).",
        light_at_z4("SphereLight", ["float inputs:intensity = 100", "float inputs:radius = 0.5", "float inputs:exposure = 1", "color3f inputs:color = (0.5, 0.5, 1)"])),
    "M03_temperature": ("Sphere light with colour temperature 3000 K enabled (warm).",
        light_at_z4("SphereLight", ["float inputs:intensity = 100", "float inputs:radius = 0.5",
                                     "bool inputs:enableColorTemperature = 1", "float inputs:colorTemperature = 3000"])),
    "M03_rect_texture": ("Rect light with a red/blue texture on its emitting side (left half red).",
        light_at_z4("RectLight", ["float inputs:intensity = 100", "float inputs:width = 4", "float inputs:height = 4",
                                   "asset inputs:texture:file = @halves.exr@"])),
    "M03_treat_as_point": ("Sphere light of radius 0.5 with treatAsPoint on: behaves as a point light.",
        light_at_z4("SphereLight", ["float inputs:intensity = 100", "float inputs:radius = 0.5",
                                     "bool treatAsPoint = 1"])),
    "M03_spot": ("Sphere light with a 30 degree cone, hard edge, 4 units above the plane. Pixels at "
                 "1 unit steps from the centre: lit, lit, lit, dark, dark.",
        light_at_z4("SphereLight", ["float inputs:intensity = 1000", "float inputs:radius = 0.1",
                                     "float inputs:shaping:cone:angle = 30", "float inputs:shaping:cone:softness = 0"], SHAPING)),
}

# name -> list of (pixel, expected rgb) filled in once measured with Karma; None = print only
EXPECTED = {}

def write(name, comment, light, body):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(TEMPLATE.format(comment=comment, light=light, name=name))
    check = os.path.join(d, "check.py")
    if os.path.exists(check):  # keeps the Karma-calibrated assertions
        return
    with open(check, "w") as f:
        f.write(CHECK.format(name=name, body=body, tol=0.06))

if __name__ == "__main__":
    import json, sys
    expected = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else {}
    for name, (comment, light) in SCENES.items():
        # a check without measured values must fail, not pass by printing
        body = expected.get(name) or 'raise SystemExit("no Karma-measured expected values yet: measure them and fill in check.py")'
        write(name, comment, light, body)
