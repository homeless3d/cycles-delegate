"""Shaderball scene for the Cycles native node help pages (docs/help/): one material on Houdini's shaderball.

`scene_usda(material, ...)` returns the text of a USD stage that references `$HH/usd/assets/shaderball/shaderball.usd`,
binds `material` (a `native_scenes.Case`, kind "surface" or "volume") to the ball's `PreviewSurface` mesh and lights it with a
fixed rig: the same dome (an HDRI shipped with Houdini) and one distant light for every image, the same camera.
`tools/make_cycles_help.py` renders it. Not a test scene: nothing here is checked against a reference.
"""
import math
import os

import native_scenes as ns

# Fixed rig (change it and every image of the help changes)
DOME_HDRI = "houdini/materialx_resources/Lights/san_giuseppe_bridge.hdr"  # under $HFS, in Houdini 21 and 22
DOME_INTENSITY = 0.9
DOME_ROTATE_Y = 200.0  # degrees: puts the bright part of the sky behind-left of the camera
SUN_INTENSITY = 2.5
SUN_ANGLE = 1.5  # degrees (soft shadow)
SUN_ROTATE = (-48.0, 38.0, 0.0)  # XYZ degrees: the light travels down and to the right of the view
BALL_CENTRE = (-0.01, 0.235, 0.0)
CAM_AZIMUTH, CAM_ELEVATION, CAM_DISTANCE = 52.0, 14.0, 1.62  # degrees from +Z towards +X, degrees up, metres
CAM_FOCAL, CAM_APERTURE = 50.0, 20.955  # mm; 24 degrees across
SIZE = 384  # final image size in pixels (rendered 3x larger, box filtered down)
SAMPLES = 40


def _look_at(eye, target, up=(0.0, 1.0, 0.0)):
    """USD row-major camera-to-world matrix (the camera looks down -Z)."""
    f = [t - e for t, e in zip(target, eye)]
    n = math.sqrt(sum(x * x for x in f))
    f = [x / n for x in f]
    r = [f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0]]
    n = math.sqrt(sum(x * x for x in r))
    r = [x / n for x in r]
    u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]
    z = [-x for x in f]
    rows = [r + [0], u + [0], z + [0], list(eye) + [1]]
    return "(" + ", ".join("(" + ", ".join(repr(round(v, 6)) for v in row) + ")" for row in rows) + ")"


def camera_matrix():
    az, el = math.radians(CAM_AZIMUTH), math.radians(CAM_ELEVATION)
    eye = (BALL_CENTRE[0] + CAM_DISTANCE * math.cos(el) * math.sin(az), BALL_CENTRE[1] + CAM_DISTANCE * math.sin(el),
           BALL_CENTRE[2] + CAM_DISTANCE * math.cos(el) * math.cos(az))
    return _look_at(eye, BALL_CENTRE)


def scene_usda(case, hfs, out_name, size=SIZE * 3, samples=SAMPLES, ball="shaderball/shaderball.usd", extra_settings=""):
    """The stage text. `hfs` is the Houdini install ($HFS), `out_name` the EXR file name."""
    hh = os.path.join(hfs, "houdini")
    mat = ns.material_text(case)
    surface_default = ""
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Cycles native node help image: material "{case.name}" on the Houdini shaderball (tools/make_cycles_help.py)
def Xform "World"
{{
    def DomeLight "dome"
    {{
        float inputs:intensity = {DOME_INTENSITY}
        asset inputs:texture:file = @{os.path.join(hfs, DOME_HDRI)}@
        float3 xformOp:rotateXYZ = (0, {DOME_ROTATE_Y}, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}

    def DistantLight "sun"
    {{
        float inputs:intensity = {SUN_INTENSITY}
        float inputs:angle = {SUN_ANGLE}
        float3 xformOp:rotateXYZ = {ns.fmt(SUN_ROTATE)}
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}

    def Camera "cam"
    {{
        float focalLength = {CAM_FOCAL}
        float horizontalAperture = {CAM_APERTURE}
        float verticalAperture = {CAM_APERTURE}
        float2 clippingRange = (0.1, 100)
        matrix4d xformOp:transform = {camera_matrix()}
        uniform token[] xformOpOrder = ["xformOp:transform"]
    }}

    def Scope "Materials"
    {{
{mat}
    }}

    def Xform "shaderball" (
        references = @{os.path.join(hh, "usd", "assets", ball)}@
    )
    {{
        over "Geometry"
        {{
            over "Calibration"
            {{
                over "EmissiveCore"
                {{
                    over "Light" (
                        active = false
                    )
                    {{
                    }}
                }}
            }}
            over "PreviewSurface" (
                prepend apiSchemas = ["MaterialBindingAPI"]
            )
            {{
                rel material:binding = </World/Materials/{case.name}>
            }}
        }}
    }}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({size}, {size})
        int cycles:samples = {samples}
        bool cycles:denoise = 1
        rel products = </Render/product>
{extra_settings}    }}

    def RenderProduct "product"
    {{
        token productName = "{out_name}"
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
