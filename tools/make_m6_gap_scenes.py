#!/usr/bin/env python3
"""Writes the scene.usda of the M6 gap scenes (deformation blur of subdivision surfaces and points).
Usage: tools/make_m6_gap_scenes.py   (from anywhere; writes into tests/scenes/M06_*)"""
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

HEADER = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    startTimeCode = 2
    endTimeCode = 2
    timeCodesPerSecond = 24
    renderSettingsPrimPath = "/Render/settings"
)

# {comment}
def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 60
        float focalLength = 50
        double shutter:open = {shopen}
        double shutter:close = {shclose}
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def Material "grey"
    {{
        token outputs:surface.connect = </World/grey/surf.outputs:surface>
        def Shader "surf"
        {{
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0.8, 0.8, 0.8)
            float inputs:roughness = 1
            float inputs:ior = 1
            token outputs:surface
        }}
    }}

    def DomeLight "dome"
    {{
        float inputs:intensity = 0.5
    }}
'''

FOOTER = '''}}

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


def write(name, comment, body, shopen=-0.5, shclose=0.5):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(HEADER.format(comment=comment, shopen=shopen, shclose=shclose) + body + FOOTER.format(name=name))


def vec(p):
    return "(%g, %g, %g)" % p


def pts(points):
    return "[" + ", ".join(vec(p) for p in points) + "]"


# 1. A flat 2 x 1 grid of faces under Catmull-Clark whose right edge moves 0 -> 1 -> 4 (frames 1, 2, 3): the outline of a
#    flat grid stays the rectangle (boundary and corners interpolate), so the coverage is the analytic profile of M06_motionblur_deform.
def grid(right):
    mid = (-2 + right) / 2
    return [(-2, -1, 0), (right, -1, 0), (right, 1, 0), (-2, 1, 0), (mid, -1, 0), (mid, 1, 0)]


samples = "\n".join("            %d: %s," % (t, pts(grid(r))) for t, r in ((1, 0), (2, 1), (3, 4)))
write("M06_motionblur_subd",
      "Deformation blur of a subdivision surface (Catmull-Clark, the USD default scheme): a flat two-face grid whose right edge moves",
      f'''
    def Mesh "stretcher" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/grey>
        uniform token subdivisionScheme = "catmullClark"
        int[] faceVertexCounts = [4, 4]
        int[] faceVertexIndices = [0, 4, 5, 3, 4, 1, 2, 5]
        point3f[] points.timeSamples = {{
{samples}
        }}
    }}
''')

# 2. The same rounded cube (a subdivided box) moved by `points` samples above and by a transform below: the refined mesh of the first
#    must look like the adaptively diced surface of the second.
box = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
faces = "[0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 2, 3, 7, 6, 0, 4, 7, 3, 1, 2, 6, 5]"
def moved(dx, dy):
    return [(x + dx, y + dy, z) for x, y, z in box]
samples = "\n".join("            %d: %s," % (t, pts(moved(dx, 1.5))) for t, dx in ((1, -2.5), (2, 0.0), (3, 2.5)))
colors = "[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 1, 1), (0.2, 0.2, 0.2)]"
write("M06_motionblur_subd_shape",
      "A subdivided cube with vertex colours blurred by deformation (top) and by transform (bottom): the same picture",
      f'''
    def Mesh "byPoints"
    {{
        uniform token subdivisionScheme = "catmullClark"
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = {faces}
        color3f[] primvars:displayColor = {colors} (interpolation = "vertex")
        point3f[] points.timeSamples = {{
{samples}
        }}
    }}

    def Mesh "byTransform"
    {{
        uniform token subdivisionScheme = "catmullClark"
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = {faces}
        color3f[] primvars:displayColor = {colors} (interpolation = "vertex")
        point3f[] points = {pts(moved(0, -1.5))}
        double3 xformOp:translate.timeSamples = {{1: (-2.5, 0, 0), 2: (0, 0, 0), 3: (2.5, 0, 0)}}
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
''')

# 3. Points (spheres of width 1) sliding as the curve test of M9: x = -1, 0, 3 at frames 1, 2, 3, shutter 1.5..2.5. The upper row moves
#    by `points` samples, the lower one by velocities (units per second) with Velocity Blur on.
def two_point_prims():
    xs = ((1, -1.0), (2, 0.0), (3, 3.0))
    samples = "\n".join("            %d: [(%g, 1.5, 0)]," % (t, x) for t, x in xs)
    return f'''
    def Points "sampled" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/grey>
        point3f[] points.timeSamples = {{
{samples}
        }}
        float[] widths = [1] (interpolation = "constant")
    }}

    def Points "velocity" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/grey>
        point3f[] points = [(0, -1.5, 0)]
        vector3f[] velocities = [(24, 0, 0)]
        float[] widths = [1] (interpolation = "constant")
        int primvars:karma:object:vblur = 1 (interpolation = "constant")
    }}
'''
write("M06_motionblur_points",
      "Deformation blur of points (spheres): from `points` samples (top) and from velocities with Velocity Blur (bottom)",
      two_point_prims())


# 4. A bar (width 1, height 4) sliding 1.5 units per frame, shutter from frame 1 to 3: the scene of the shutter curve and rolling shutter
#    checks (the variants set cycles:camera:shutter_curve, rolling_shutter...). x = -1.5, 0, 1.5 at frames 1, 2, 3.
def slider(name, comment):
    write(name, comment, '''
    def Mesh "bar" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/grey>
        uniform token subdivisionScheme = "none"
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-0.5, -2, 0), (0.5, -2, 0), (0.5, 2, 0), (-0.5, 2, 0)]
        double3 xformOp:translate.timeSamples = {1: (-1.5, 0, 0), 2: (0, 0, 0), 3: (1.5, 0, 0)}
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
''', shopen=-1, shclose=1)


slider("M06_shutter_curve", "Shutter curve: a bar sliding over a two-frame shutter; the variants weight the exposure time")
slider("M06_rolling_shutter", "Rolling shutter: the same bar; every row is exposed at its own time across the shutter")


# 5. Five small quads on a plane in front of a perspective camera whose aperture (40 x 20) is not the aspect of the image: the framing
#    depends on aspectRatioConformPolicy (the check sets it and the resolution in variants).
marks = [(0, 0), (-2, 0), (2, 0), (0, -1), (0, 1)]
quads = ""
for i, (x, y) in enumerate(marks):
    h = 0.2
    quads += f'''
    def Mesh "mark{i}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/grey>
        uniform token subdivisionScheme = "none"
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = {pts([(x - h, y - h, 0), (x + h, y - h, 0), (x + h, y + h, 0), (x - h, y + h, 0)])}
    }}
'''
text = HEADER.format(comment="aspectRatioConformPolicy: marks on a plane seen by a 40 x 20 mm aperture", shopen=-0.5, shclose=0.5) + quads + FOOTER.format(name="M06_aspect_conform")
text = text.replace('token projection = "orthographic"', 'token projection = "perspective"').replace("float horizontalAperture = 120", "float horizontalAperture = 40").replace("float verticalAperture = 60", "float verticalAperture = 20").replace("float focalLength = 50", "float focalLength = 40").replace("(0, 0, 20)", "(0, 0, 10)").replace("int2 resolution = (192, 96)", "int2 resolution = (96, 96)")
os.makedirs(os.path.join(ROOT, "M06_aspect_conform"), exist_ok=True)
with open(os.path.join(ROOT, "M06_aspect_conform", "scene.usda"), "w") as f:
    f.write(text)


# 6. Bokeh: a small emitter (16 cm across, about 5 px) 500 cm from a 50 mm f/0.5 camera focused at 50 cm, on a centimetre stage, blurs to a disc of about 36 px
#    (128 x 128). The checks vary the aperture shape (cycles:camera:blades, blades_rotation, aperture_ratio).
text = HEADER.format(comment="Bokeh: an out of focus small emitter, 500 cm from a 50 mm f/0.5 camera focused at 50 cm", shopen=-0.5, shclose=0.5)
text = text.replace("metersPerUnit = 1", "metersPerUnit = 0.01", 1)
text = text.replace('token projection = "orthographic"', 'token projection = "perspective"')
text = text.replace("float horizontalAperture = 120", "float horizontalAperture = 36").replace("float verticalAperture = 60", "float verticalAperture = 36")
text = text.replace("float focalLength = 50", "float focalLength = 50\n        float fStop = 0.5\n        float focusDistance = 50\n        float2 clippingRange = (1, 10000)")
text = text.replace("        double3 xformOp:translate = (0, 0, 20)\n        uniform token[] xformOpOrder = [\"xformOp:translate\"]\n", "")
text = text.replace("double shutter:open = -0.5\n        double shutter:close = 0.5\n", "")
text = text.replace('''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
''', '''    def Material "glow"
    {
        token outputs:surface.connect = </World/glow/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor = (4, 4, 4)
            float inputs:roughness = 1
            float inputs:ior = 1
            token outputs:surface
        }
    }

    def Sphere "lamp" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/glow>
        double radius = 8
        double3 xformOp:translate = (0, 0, -500)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
''')
text += FOOTER.format(name="M06_bokeh").replace("int cycles:samples = 128", "int cycles:samples = 1024")
text = text.replace("int2 resolution = (192, 96)", "int2 resolution = (128, 128)")
text = text.replace("    startTimeCode = 2\n    endTimeCode = 2\n", "")
os.makedirs(os.path.join(ROOT, "M06_bokeh"), exist_ok=True)
with open(os.path.join(ROOT, "M06_bokeh", "scene.usda"), "w") as f:
    f.write(text)


# 7. What a keyframed Transform LOP leaves on the stage: one time sample, at the frame being cooked. Nothing can blur from that (Karma neither); the check adds
#    what the Motion Blur LOP writes, samples either side of the frame.
write("M06_motionblur_single_sample",
      "A sphere with one transform time sample, at the frame: what a keyframed Transform LOP writes. Nothing to blur from, in Karma either",
      '''
    def Sphere "ball" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/grey>
        double radius = 1
        double3 xformOp:translate.timeSamples = {2: (0, 0, 0)}
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
''')
