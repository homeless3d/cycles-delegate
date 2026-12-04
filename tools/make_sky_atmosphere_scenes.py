#!/usr/bin/env python3
"""Writes tests/scenes/M03_sky_atmosphere/scene.usda: Karma's Sky Atmosphere, and variants of the same scene:
- M03_sky_atmosphere_nishita: the sun's `inputs:cycles:light:sky_model` set to "Nishita" (Cycles' Nishita sky in the
  place of Karma's model)
- M03_sky_atmosphere_ground: the ground seen by the camera (`groundvisibility` "*") and lowered 1000 m below sea level
  (`groundoffset`), the atmosphere's `karma:object:lpetag` "sky" and an AOV of that light group
- M03_sky_atmosphere_backside: `renderbackside` on: below the horizon, the atmosphere on the other side of the planet
- M03_sky_atmosphere_dome: a textured dome light (../M03_dome_hdri/halves.exr) seen through the atmosphere

The KarmaSkyAtmosphere prim and the distant light are what the Karma Physical Sky LOP authors in its Atmospheric mode
(Houdini 21 and 22 author the same primvars), with the sun moved to 20 degrees up towards +X. The camera stands 100 m
above sea level and looks at the horizon; a grey floor and a grey wall turned towards the sun show the light that reaches
the ground. check.py is written by hand: its values are Karma 22 measurements, see the top of that file.

`karma:global:pixeloracle` "uniform" makes Karma take every sample (its variance oracle stops early on the noisy
atmosphere); Cycles does not read it.
"""
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

# The primvars of the Karma Physical Sky LOP's atmosphere prim, at their defaults
ATMOSPHERE = [
    ("bool", "enableatmosphere", "1"),
    ("color3f", "extraabsorpcoeff", "(6.5e-7, 0.00000188, 8.6e-8)"),
    ("float", "extraaltitude", "25000"),
    ("float", "extrawidth", "30000"),
    ("color3f", "groundalbedo", "(0.2, 0.2, 0.2)"),
    ("float", "groundoffset", "0"),
    ("bool", "groundreceiveshadow", "0"),
    ("string", "groundvisibility", '"-primary"'),
    ("string", "karma:object:lpetag", '""'),
    ("int", "karma:object:volumelimit", "1"),
    ("float2", "lutdim", "(256, 256)"),
    ("color3f", "mieabsorpcoeff", "(0.0000045, 0.0000045, 0.0000045)"),
    ("float", "miedist", "1200"),
    ("float", "miephase", "0.8"),
    ("color3f", "miescattercoeff", "(0.000004, 0.000004, 0.000004)"),
    ("string", "ociofrom", '"lin_rec709"'),
    ("vector3f", "planetcenter", "(0, -6371000, 0)"),
    ("color3f", "rayleighcoeff", "(0.000006, 0.000012, 0.000027)"),
    ("float", "rayleighdist", "8000"),
    ("bool", "renderbackside", "0"),
    ("float", "sealevel", "6370900"),
    ("bool", "solidalphainipr", "1"),
    ("float", "stepsizemax", "2500"),
    ("float", "stepsizemin", "250"),
]


def quad(name, points):
    pts = ", ".join("(%g, %g, %g)" % p for p in points)
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [{pts}]
        uniform token subdivisionScheme = "none"
        uniform bool doubleSided = 1
        rel material:binding = </World/Materials/grey>
    }}
'''


def wall():
    # 1.2 x 1.2, centre (-1, 0.25, -3.5), facing (1, 0, 1) / sqrt(2): towards the camera and the sun
    c, t, h = (-1.0, 0.25, -3.5), (0.6 * 0.70710678, 0.0, -0.6 * 0.70710678), (0.0, 0.6, 0.0)
    p = lambda a, b: tuple(round(c[i] + a * t[i] + b * h[i], 6) for i in range(3))
    return quad("wall", [p(-1, -1), p(1, -1), p(1, 1), p(-1, 1)])


def scene(name, model=None, overrides={}, dome=False, lightgroup=None, title=None):
    sky_model = f'\n        string inputs:cycles:light:sky_model = "{model}"' if model else ""
    prims = "\n".join(f'        {t} primvars:{n} = {overrides.get(n, v)} ( interpolation = "constant" )' for t, n, v in ATMOSPHERE)
    dome_light = '''    def DomeLight "dome"
    {
        asset inputs:texture:file = @../M03_dome_hdri/halves.exr@
        float inputs:intensity = 0.02
        bool inputs:karma:light:renderlightgeo = 1
    }
''' if dome else ""
    lightgroup_var = f'''
    def RenderVar "C_{lightgroup}"
    {{
        uniform token dataType = "color3f"
        uniform string sourceName = "C.*<L.'{lightgroup}'>"
        uniform token sourceType = "lpe"
        string driver:parameters:aov:name = "C_{lightgroup}"
    }}
''' if lightgroup else ""
    ordered = "[</Render/color>, </Render/C_%s>]" % lightgroup if lightgroup else "</Render/color>"
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# {title or "Karma Sky Atmosphere (the Karma Physical Sky LOP in Atmospheric mode, defaults) lit by its sun, 20 degrees up towards +X."}
# Camera 100 m above sea level looking at the horizon; a grey floor and a grey wall facing (1, 0, 1).
def Xform "World"
{{
    def Camera "cam"
    {{
        float horizontalAperture = 36
        float verticalAperture = 36
        float focalLength = 18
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
{quad("floor", [(-3, -1, -4), (-3, -1, -1.2), (3, -1, -1.2), (3, -1, -4)])}{wall()}    def DistantLight "sun"
    {{
        float inputs:angle = 0.51
        float inputs:intensity = 1
        bool inputs:normalize = 1{sky_model}
        double xformOp:rotateX:altitude = -20
        double xformOp:rotateY:azimuth = 90
        uniform token[] xformOpOrder = ["xformOp:rotateY:azimuth", "xformOp:rotateX:altitude"]
    }}
{dome_light}    def KarmaSkyAtmosphere "atmosphere"
    {{
{prims}
    }}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int karma:global:pathtracedsamples = 1024
        int karma:global:samplesperpixel = 1024
        token karma:global:pixeloracle = "uniform"
        int samples = 128
        int2 resolution = (64, 64)
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "{name}.exr"
        rel orderedVars = {ordered}
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
{lightgroup_var}}}
'''


if __name__ == "__main__":
    scenes = {
        "M03_sky_atmosphere": {},
        "M03_sky_atmosphere_nishita": dict(model="Nishita", title="Karma Sky Atmosphere drawn with Cycles' Nishita sky (inputs:cycles:light:sky_model on its sun)."),
        "M03_sky_atmosphere_ground": dict(overrides={"groundvisibility": '"*"', "groundoffset": "1000",
                                                     "karma:object:lpetag": '"sky"'}, lightgroup="sky",
                                          title="Karma Sky Atmosphere with its ground seen by the camera, lowered 1000 m (groundoffset), and an LPE tag."),
        "M03_sky_atmosphere_backside": dict(overrides={"renderbackside": "1"},
                                            title="Karma Sky Atmosphere with renderbackside: the atmosphere on the planet's other side below the horizon."),
        "M03_sky_atmosphere_dome": dict(dome=True, title="Karma Sky Atmosphere in front of a textured dome light seen by the camera."),
    }
    for name, options in scenes.items():
        d = os.path.join(ROOT, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "scene.usda"), "w") as f:
            f.write(scene(name, **options))
        print(d)
