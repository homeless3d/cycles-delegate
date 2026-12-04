#!/usr/bin/env python3
"""Writes the scene.usda of the M6 motion scenes of the second gap pass: moving lights (point, area, spot, distant), primvars that
change over the shutter, subdivision surfaces on their limit surface and the polygonal bokeh of kma_physicallens.
Usage: tools/make_m6_motion_gap_scenes.py   (from anywhere; writes into tests/scenes/M06_*; the checks and karma.json are by hand)"""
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
        float horizontalAperture = 400
        float verticalAperture = 200
        float focalLength = 50
        double shutter:open = -0.5
        double shutter:close = 0.5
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
'''

# Scenes compared through their alpha leave the render product to husk: with a raw "color" render var Karma 22 writes a hit mask
# for alpha (1 wherever a sample hit), not the coverage
NO_PRODUCT = '''}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({w}, {h})
        int karma:global:samplesperpixel = 256
        int karma:global:pathtracedsamples = 256
        int cycles:samples = 256
        bool cycles:adaptive_sampling = 0
    }}
}}
'''

FOOTER = '''}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (400, 200)
        int karma:global:samplesperpixel = 256
        int karma:global:pathtracedsamples = 256
        int cycles:samples = 256
        bool cycles:adaptive_sampling = 0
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


def write(name, comment, body):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(HEADER.format(comment=comment) + body + FOOTER.format(name=name))


def floor(name, y0, y1):
    return f'''
    def Mesh "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        rel material:binding = </World/grey>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-30, {y0}, 0), (30, {y0}, 0), (30, {y1}, 0), (-30, {y1}, 0)]
        uniform token subdivisionScheme = "none"
    }}
'''


# 1. Four lights that move over the shutter (frames 1, 2, 3; the shutter is frame 1.5 to 2.5), each over a floor of its own
#    (their light spills a little on the others, in Karma as well): a sphere light and a rect light that slide, a spot light that
#    swings and a rect light that tilts. Karma 22 smears the lit spot; the profile along the floor is compared with its own.
write("M06_motionblur_lights",
      "Lights that move: sphere and rect lights slide (rows 1 and 2), a spot swings and a rect light tilts (rows 3 and 4)",
      floor("floor1", 5, 10) + floor("floor2", 0, 5) + floor("floor3", -5, 0) + floor("floor4", -10, -5) + '''
    def SphereLight "sphere"
    {
        float inputs:intensity = 60
        float inputs:radius = 0.2
        double3 xformOp:translate.timeSamples = { 1: (-8, 7.5, 1.5), 2: (0, 7.5, 1.5), 3: (8, 7.5, 1.5) }
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def RectLight "rect"
    {
        float inputs:intensity = 60
        float inputs:width = 2
        float inputs:height = 1
        double3 xformOp:translate.timeSamples = { 1: (-8, 2.5, 1.5), 2: (0, 2.5, 1.5), 3: (8, 2.5, 1.5) }
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def SphereLight "spot" (prepend apiSchemas = ["ShapingAPI"])
    {
        float inputs:intensity = 4000
        float inputs:radius = 0.1
        float inputs:shaping:cone:angle = 15
        float inputs:shaping:cone:softness = 0.3
        double3 xformOp:translate = (0, -2.5, 3)
        float3 xformOp:rotateXYZ.timeSamples = { 1: (0, -60, 0), 2: (0, 0, 0), 3: (0, 60, 0) }
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }
    def RectLight "tilt"
    {
        float inputs:intensity = 60
        float inputs:width = 2
        float inputs:height = 1
        double3 xformOp:translate = (0, -7.5, 2)
        float3 xformOp:rotateXYZ.timeSamples = { 1: (0, -60, 0), 2: (0, 0, 0), 3: (0, 60, 0) }
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }
''')

# 2. A distant light that turns 90 degrees either side of frame 2 about Y (45 degrees over the shutter), a sphere on the floor:
#    the terminator of the sphere and the shadow on the floor smear (the shadow ray has the time of the path).
write("M06_motionblur_light_distant",
      "A distant light that turns over the shutter: the shading of a sphere and its shadow on a floor smear",
      floor("floor", -10, 10) + '''
    def Sphere "ball" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/grey>
        double radius = 2.5
        double3 xformOp:translate = (0, 0, 2.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def DistantLight "sun"
    {
        float inputs:intensity = 10000
        float inputs:angle = 0.53
        float3 xformOp:rotateXYZ.timeSamples = { 1: (0, -90, 0), 2: (0, 0, 0), 3: (0, 90, 0) }
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }
''')


# 3. Primvars that change over the shutter: a colour (displayColor) of a still prim goes red, green, red over frames 1, 2, 3.
#    Rows (y = 4, 2, 0, -2): constant, vertex (one side keeps white), per face, and a primvar the material reads.
#    Karma 22 mixes the colour over the shutter. Dome light 1: the picture is albedo x colour.
def quad(name, y, extra, interp, samples, faces=1):
    pts = {1: "[(-3, %g, 0), (3, %g, 0), (3, %g, 0), (-3, %g, 0)]" % (y - 0.6, y - 0.6, y + 0.6, y + 0.6),
           2: "[(-3, %g, 0), (0, %g, 0), (3, %g, 0), (3, %g, 0), (0, %g, 0), (-3, %g, 0)]" % ((y - 0.6, y - 0.6, y - 0.6, y + 0.6, y + 0.6, y + 0.6))}[2 if faces == 2 else 1]
    counts = "[4]" if faces == 1 else "[4, 4]"
    indices = "[0, 1, 2, 3]" if faces == 1 else "[0, 1, 4, 5, 1, 2, 3, 4]"
    t = {1: samples[0], 2: samples[1], 3: samples[2]}
    stamps = ", ".join("%d: %s" % (k, v) for k, v in t.items())
    return f'''
    def Mesh "{name}"
    {{
        int[] faceVertexCounts = {counts}
        int[] faceVertexIndices = {indices}
        point3f[] points = {pts}
        uniform token subdivisionScheme = "none"
        color3f[] primvars:displayColor = {samples[1]} (interpolation = "{interp}")
        color3f[] primvars:displayColor.timeSamples = {{ {stamps} }}
{extra}    }}
'''

R, G = "(1, 0, 0)", "(0, 1, 0)"
write("M06_motionblur_primvar",
      "A colour that changes over the shutter (red, green, red over frames 1 to 3) on prims that stand still: constant, vertex, "
      "per face",
      '''
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }
''' + quad("constant", 4, "", "constant", ["[%s]" % R, "[%s]" % G, "[%s]" % R])
      + quad("vertex", 1.5, "", "vertex",
             ["[%s, (1, 1, 1), (1, 1, 1), %s]" % (R, R) if False else "[%s, (1, 1, 1), (1, 1, 1), %s]" % (R, R),
              "[%s, (1, 1, 1), (1, 1, 1), %s]" % (G, G),
              "[%s, (1, 1, 1), (1, 1, 1), %s]" % (R, R)]).replace(
          "point3f[] points = [(-3, 0.9, 0), (3, 0.9, 0), (3, 2.1, 0), (-3, 2.1, 0)]", "point3f[] points = [(-3, 0.9, 0), (3, 0.9, 0), (3, 2.1, 0), (-3, 2.1, 0)]")
      + quad("faces", -1.5, "", "uniform",
             ["[%s, %s]" % (R, G), "[%s, %s]" % (G, R), "[%s, %s]" % (R, G)], faces=2))


# 4. The bokeh of Karma's physical lens: M06_bokeh's scene (an out of focus emitter, 50 mm f/0.5) seen through a kma_physicallens
#    with a polygonal bokeh of five sides. The check varies the lens (disc, rotation, anisotropy) and compares with Karma 22.
def lens_bokeh():
    src = open(os.path.join(ROOT, "M06_bokeh", "scene.usda")).read()
    s = src.replace('''    def Camera "cam"
    {''', '''    def Camera "cam" (
        prepend apiSchemas = ["MaterialBindingAPI", "KarmaCameraAPI"]
    )
    {
        bool karma:camera:use_lensshader = 1
        rel material:binding = </World/lens>''')
    s = s.replace('''    def Material "grey"''', '''    def Material "lens"
    {
        token outputs:kma:surface.connect = </World/lens/shader.outputs:surface>
        def Shader "shader"
        {
            uniform token info:id = "kma_physicallens"
            string inputs:lens_projection = "perspective"
            string inputs:bokeh_shape = "poly"
            int inputs:numsides = 5
            token outputs:surface
        }
    }

    def Material "grey"''', 1)
    s = s.replace("int cycles:samples = 1024", "int cycles:samples = 1024\n        int karma:global:samplesperpixel = 1024\n        int karma:global:pathtracedsamples = 1024")
    s = s.replace("M06_bokeh.exr", "M06_bokeh_lens.exr")
    s = s.replace("# Bokeh: an out of focus small emitter", "# Bokeh through a kma_physicallens (polygon of 5 sides): an out of focus small emitter")
    d = os.path.join(ROOT, "M06_bokeh_lens")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "scene.usda"), "w").write(s)


lens_bokeh()


# 5. Subdivision surfaces that move, on their limit surface. A cube (coarse Catmull-Clark, 5 units) whose points move by 0.08 over
#    the shutter, so it is refined on the CPU (here at level 2, where the refined vertices are control points of a limit surface that
#    is a good deal rounder) above, the same cube still below, diced by Cycles. With the limit evaluation both are the
#    same surface. Right: with every edge creased (a sharp cube) the shading must be sharp across the edges too (normals split).
CUBE = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
CUBE_FACES = "[0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 2, 3, 7, 6, 0, 4, 7, 3, 1, 2, 6, 5]"
CUBE_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]


def cube(name, x0, y0, moving, creased=False, level=2):
    def pts(dx):
        return "[" + ", ".join("(%g, %g, %g)" % (x0 + 2.5 * x + dx, y0 + 2.5 * y, 2.5 * z) for x, y, z in CUBE) + "]"
    points = ("\n        point3f[] points.timeSamples = { 1: %s, 2: %s, 3: %s }" % (pts(-0.08), pts(0), pts(0.08))) if moving else \
        "\n        point3f[] points = %s" % pts(0)
    crease = ""
    if creased:
        crease = '''
        int[] creaseLengths = [%s]
        int[] creaseIndices = [%s]
        float[] creaseSharpnesses = [%s]''' % (", ".join(["2"] * 12), ", ".join("%d, %d" % e for e in CUBE_EDGES), ", ".join(["10"] * 12))
    return f'''
    def Mesh "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        rel material:binding = </World/grey>
        uniform token subdivisionScheme = "catmullClark"
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = {CUBE_FACES}{points}{crease}
        int primvars:cycles:object:subd_motion_level = {level}
    }}
'''


LIGHTS = '''
    def DomeLight "dome"
    {
        float inputs:intensity = 0.4
    }
    def DistantLight "sun"
    {
        float inputs:intensity = 10000
        float3 xformOp:rotateXYZ = (-35, 40, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }
'''
write("M06_motionblur_subd_limit",
      "A subdivision cube that moves, refined on the CPU at level 2 (above), against the still one diced by Cycles (below); "
      "on the right with every edge creased",
      LIGHTS + cube("moving", -7, 5, True) + cube("still", -7, -5, False) + cube("moving_sharp", 7, 5, True, True) +
      cube("still_sharp", 7, -5, False, True))


# 6. True displacement of a subdivision surface that moves. A four-corner Catmull-Clark plane (2.5 wide) with the plateau texture of
#    M04_displacement (the middle half of u lifted by 0.5 along the normal), seen almost edge-on, slides 1.5 units over the
#    shutter by `points` (left: refined on the CPU, which pushes its vertices around) and by a transform (right: diced by Cycles).
def displace_scene():
    import shutil
    d = os.path.join(ROOT, "M06_motionblur_subd_displace")
    os.makedirs(d, exist_ok=True)
    shutil.copy(os.path.join(ROOT, "M04_displacement", "plateau.png"), os.path.join(d, "plateau.png"))

    def plane(name, x0, moving_points):
        def pts(dx):
            return "[(%g, 0, 1), (%g, 0, 1), (%g, 0, -1), (%g, 0, -1)]" % (x0 - 1.25 + dx, x0 + 1.25 + dx, x0 + 1.25 + dx, x0 - 1.25 + dx)
        if moving_points:
            geometry = "point3f[] points.timeSamples = { 1: %s, 2: %s, 3: %s }" % (pts(-1.5), pts(0), pts(1.5))
            xform = ""
        else:
            geometry = "point3f[] points = %s" % pts(0)
            xform = '''
        double3 xformOp:translate.timeSamples = { 1: (-1.5, 0, 0), 2: (0, 0, 0), 3: (1.5, 0, 0) }
        uniform token[] xformOpOrder = ["xformOp:translate"]'''
        return f'''
    def Mesh "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        {geometry}
        uniform token subdivisionScheme = "catmullClark"
        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (interpolation = "vertex")
        rel material:binding = </World/true>{xform}
    }}
'''

    body = '''
    def DomeLight "ambient"
    {
        float inputs:intensity = 1
    }
    def Material "true"
    {
        token outputs:mtlx:surface.connect = </World/true/ss.outputs:out>
        token outputs:mtlx:displacement.connect = </World/true/disp.outputs:out>
        def Shader "ss"
        {
            uniform token info:id = "ND_standard_surface_surfaceshader"
            color3f inputs:base_color = (0.8, 0.8, 0.8)
            token outputs:out
        }
        def Shader "disp"
        {
            uniform token info:id = "ND_displacement_float"
            float inputs:displacement.connect = </World/true/tex.outputs:out>
            float inputs:scale = 0.5
            token outputs:out
        }
        def Shader "tex"
        {
            uniform token info:id = "ND_image_float"
            asset inputs:file = @./plateau.png@
            string inputs:uaddressmode = "clamp"
            float outputs:out
        }
    }
''' + plane("by_points", -3.5, True) + plane("by_transform", 3.5, False)
    s = HEADER.format(comment="A subdivision plane with true displacement (a plateau) that slides: by points (refined on the CPU) and by a transform (diced)",
                      ).replace("float horizontalAperture = 400", "float horizontalAperture = 120").replace("float verticalAperture = 200", "float verticalAperture = 40")
    s = s.replace('''        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]''', '''        double3 xformOp:translate = (0, 3.4730, 19.696)
        float xformOp:rotateX = -10
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateX"]''')
    foot = NO_PRODUCT.format(w=192, h=64)
    open(os.path.join(d, "scene.usda"), "w").write(s + body + foot)


displace_scene()


# 7. A PointInstancer's own motion:blurScale (0.5): UsdImaging does not publish it, the delegate reads it from the stage. y = 2: positions
#    -4 -> 0 -> 4 over frames 1, 2, 3 (x -2 .. 2 over the shutter, blurred over -1 .. 1 with the scale), y = 0: velocities (4 units per frame).
def instance_blur_scale():
    def instancer(name, y, body):
        return f'''
    def PointInstancer "{name}" (prepend apiSchemas = ["MotionAPI"])
    {{
        rel prototypes = [</World/{name}/proto>]
        int[] protoIndices = [0]
        float motion:blurScale = 0.5{body}
        def Mesh "proto" (prepend apiSchemas = ["MaterialBindingAPI"])
        {{
            rel material:binding = </World/emit>
            int[] faceVertexCounts = [4]
            int[] faceVertexIndices = [0, 1, 2, 3]
            uniform token subdivisionScheme = "none"
            point3f[] points = [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)]
        }}
    }}
'''
    body = '''
    def Material "emit"
    {
        token outputs:surface.connect = </World/emit/s.outputs:surface>
        def Shader "s"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor = (1, 1, 1)
            float inputs:specular = 0
            token outputs:surface
        }
    }
''' + instancer("positions", 2, '''
        point3f[] positions.timeSamples = { 1: [(-4, 2, 0)], 2: [(0, 2, 0)], 3: [(4, 2, 0)] }''') \
        + instancer("velocity", 0, '''
        point3f[] positions = [(0, 0, 0)]
        int primvars:karma:object:instance_vblur = 1
        vector3f[] velocities = [(96, 0, 0)]''')
    s = HEADER.format(comment="A PointInstancer's own motion:blurScale 0.5: instance positions and velocities").replace(
        "float horizontalAperture = 400", "float horizontalAperture = 200").replace("float verticalAperture = 200", "float verticalAperture = 100")
    s = s.replace("timeCodesPerSecond = 24", "timeCodesPerSecond = 24\n    framesPerSecond = 24")
    d = os.path.join(ROOT, "M06_motionblur_instance_blur_scale")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "scene.usda"), "w").write(s + body + NO_PRODUCT.format(w=400, h=200))


instance_blur_scale()


# 5. Primvars that change over the shutter on prims that move (fourth gap pass, core patch 0034): a quad 1 wide slides from x = -2 to
#    2 over the shutter (-4, 0, 4 at frames 1, 2, 3) while its colour goes from red at frame 1 to green at frame 3, so the left end
#    of the sweep is red and the right end green (the mean over the shutter would make the sweep one yellow). Rows (y = 4.5, 1.5,
#    -1.5, -4.5): constant displayColor moved by a transform, vertex displayColor moved by its points, a float3 primvar a material
#    reads, and an animated `st` that reads a ramp texture (red to green). The vertex colours have a sample at frame 2 too, where the
#    points have one: without it Karma 22 holds the colour of frame 3 from frame 2 on (measured), not their interpolation.
def png_rgb(path, rows):
    import struct
    import zlib
    raw = b"".join(b"\0" + bytes(v for px in r for v in px) for r in rows)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def moving_primvars():
    def mesh(name, y, extra, transform=True):
        pts = "[(-0.5, -0.8, 0), (0.5, -0.8, 0), (0.5, 0.8, 0), (-0.5, 0.8, 0)]"
        if transform:
            where = f'''
        point3f[] points = {pts}
        double3 xformOp:translate.timeSamples = {{ 1: (-4, {y}, 0), 2: (0, {y}, 0), 3: (4, {y}, 0) }}
        uniform token[] xformOpOrder = ["xformOp:translate"]'''
        else:
            at = lambda dx: "[(%g, %g, 0), (%g, %g, 0), (%g, %g, 0), (%g, %g, 0)]" % (
                dx - 0.5, y - 0.8, dx + 0.5, y - 0.8, dx + 0.5, y + 0.8, dx - 0.5, y + 0.8)
            where = f'''
        point3f[] points = {at(0)}
        point3f[] points.timeSamples = {{ 1: {at(-4)}, 2: {at(0)}, 3: {at(4)} }}'''
        return f'''
    def Mesh "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        uniform token subdivisionScheme = "none"{where}
{extra}    }}
'''
    R4, G4 = "[(1, 0, 0), (1, 0, 0), (1, 0, 0), (1, 0, 0)]", "[(0, 1, 0), (0, 1, 0), (0, 1, 0), (0, 1, 0)]"
    M4 = "[(0.5, 0.5, 0), (0.5, 0.5, 0), (0.5, 0.5, 0), (0.5, 0.5, 0)]"
    body = '''
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }

    def Material "tinted"
    {
        token outputs:surface.connect = </World/tinted/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor.connect = </World/tinted/tint.outputs:result>
            float inputs:roughness = 1
            token outputs:surface
        }
        def Shader "tint"
        {
            uniform token info:id = "UsdPrimvarReader_float3"
            string inputs:varname = "tint"
            float3 outputs:result
        }
    }

    def Material "textured"
    {
        token outputs:surface.connect = </World/textured/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor.connect = </World/textured/tex.outputs:rgb>
            float inputs:roughness = 1
            token outputs:surface
        }
        def Shader "tex"
        {
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @./ramp.png@
            token inputs:sourceColorSpace = "raw"
            float2 inputs:st.connect = </World/textured/st.outputs:result>
            float3 outputs:rgb
        }
        def Shader "st"
        {
            uniform token info:id = "UsdPrimvarReader_float2"
            string inputs:varname = "st"
            float2 outputs:result
        }
    }
''' + mesh("constant", 4.5, '''        color3f[] primvars:displayColor = [(0.5, 0.5, 0)] (interpolation = "constant")
        color3f[] primvars:displayColor.timeSamples = { 1: [(1, 0, 0)], 3: [(0, 1, 0)] }
''') + mesh("vertex", 1.5, f'''        color3f[] primvars:displayColor = {R4} (interpolation = "vertex")
        color3f[] primvars:displayColor.timeSamples = {{ 1: {R4}, 2: {M4}, 3: {G4} }}
''', transform=False) + mesh("primvar", -1.5, f'''        rel material:binding = </World/tinted>
        color3f[] primvars:tint = {R4} (interpolation = "vertex")
        color3f[] primvars:tint.timeSamples = {{ 1: {R4}, 3: {G4} }}
''') + mesh("uv", -4.5, '''        rel material:binding = </World/textured>
        texCoord2f[] primvars:st = [(0.5, 0.5), (0.5, 0.5), (0.5, 0.5), (0.5, 0.5)] (interpolation = "vertex")
        texCoord2f[] primvars:st.timeSamples = { 1: [(0, 0.5), (0, 0.5), (0, 0.5), (0, 0.5)], 3: [(1, 0.5), (1, 0.5), (1, 0.5), (1, 0.5)] }
''')
    write("M06_motionblur_primvar_moving",
          "Primvars that change over the shutter on prims that move: red at the start of the sweep, green at its end", body)
    # 256 texels from red to green (raw 8 bit); a texel is read at the centre, so st 0 and 1 are the pure colours within 1/512
    png_rgb(os.path.join(ROOT, "M06_motionblur_primvar_moving", "ramp.png"),
            [[(round(255 * (1 - (i + 0.5) / 256)), round(255 * (i + 0.5) / 256), 0) for i in range(256)]] * 2)


moving_primvars()


# 6. Karma's velocity blur of volumes (fourth gap pass): the moving box of M05_vdb_velocity (absorption 1), the box with a density
#    ramp along x and the box with a velocity sheared in y (tools/make_volume_vdbs.py), all with vblur 1 over a shutter of one frame.
#    Karma 22 sweeps each voxel along its velocity at full density (with a render product, see below).
def volume_blur():
    def vol(name, y, vdb):
        return f'''
    def Volume "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        rel material:binding = </World/absorb>
        rel field:density = </World/{name}/density>
        rel field:vel = </World/{name}/vel>
        int primvars:karma:object:vblur = 1 (interpolation = "constant")
        double3 xformOp:translate = (0, {y}, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        def OpenVDBAsset "density"
        {{
            asset filePath = @{vdb}@
            token fieldName = "density"
        }}
        def OpenVDBAsset "vel"
        {{
            asset filePath = @{vdb}@
            token fieldName = "vel"
        }}
    }}
'''
    body = '''
    def Material "absorb"
    {
        token outputs:volume.connect = </World/absorb/vol.outputs:out>
        def Shader "vol"
        {
            uniform token info:id = "kma_volume"
            color3f inputs:absorption.connect = </World/absorb/a.outputs:out>
            token outputs:out
        }
        def Shader "d"
        {
            uniform token info:id = "ND_geompropvalue_float"
            string inputs:geomprop = "density"
            float outputs:out
        }
        def Shader "a"
        {
            uniform token info:id = "ND_multiply_color3FA"
            color3f inputs:in1 = (1, 1, 1)
            float inputs:in2.connect = </World/absorb/d.outputs:out>
            color3f outputs:out
        }
    }

    def Material "glow"
    {
        token outputs:surface.connect = </World/glow/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor = (1, 1, 1)
            token outputs:surface
        }
    }

    def Mesh "backdrop" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/glow>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-30, -30, -5), (30, -30, -5), (30, 30, -5), (-30, 30, -5)]
        uniform token subdivisionScheme = "none"
    }
''' + vol("box", 2.5, "../M05_vdb_velocity/moving.vdb") + vol("ramp", 0, "ramp.vdb") + vol("shear", -2.5, "shear.vdb")
    s = HEADER.format(comment="Volumes with velocity blur: a box, a box with a density ramp, a box with a sheared velocity").replace(
        "float horizontalAperture = 400", "float horizontalAperture = 160").replace("float verticalAperture = 200", "float verticalAperture = 90")
    d = os.path.join(ROOT, "M06_motionblur_volume")
    os.makedirs(d, exist_ok=True)
    # With a render product (as the Karma Render Settings LOP writes): Karma 22 keeps the swept volume dense with one; with husk's
    # default product (no product authored) it gives the mean over the shutter, as Cycles' lookup offset does (measured)
    open(os.path.join(d, "scene.usda"), "w").write(s + body + FOOTER.format(name="M06_motionblur_volume").replace(
        "int2 resolution = (400, 200)", "int2 resolution = (128, 72)"))


volume_blur()


# 7. Primvars that change over the shutter on curves and points that move (core patch 0034): as M06_motionblur_primvar_moving, a
#    prim 1 wide slides from x = -2 to 2 over the shutter while its colour goes from red (frame 1) to green (frame 3). Rows
#    (y = 4.5, 2.25, 0, -2.25, -4.5): round curves with vertex displayColor, flat ribbons (curve_style 0) with constant
#    displayColor, round curves with a float3 primvar the material reads, point spheres with constant displayColor, point discs
#    (point_style 0) with a per-point primvar the material reads.
def moving_primvars_curves_points():
    def xform(y):
        return f'''
        double3 xformOp:translate.timeSamples = {{ 1: (-4, {y}, 0), 2: (0, {y}, 0), 3: (4, {y}, 0) }}
        uniform token[] xformOpOrder = ["xformOp:translate"]'''
    R2, M2, G2 = "[(1, 0, 0), (1, 0, 0)]", "[(0.5, 0.5, 0), (0.5, 0.5, 0)]", "[(0, 1, 0), (0, 1, 0)]"

    def curve(name, y, extra):
        return f'''
    def BasisCurves "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        uniform token type = "linear"
        int[] curveVertexCounts = [2]
        point3f[] points = [(0, -0.6, 0), (0, 0.6, 0)]
        float[] widths = [1] (interpolation = "constant"){xform(y)}
{extra}    }}
'''

    def points(name, y, extra):
        return f'''
    def Points "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        point3f[] points = [(0, 0, 0)]
        float[] widths = [1] (interpolation = "constant"){xform(y)}
{extra}    }}
'''
    src = open(os.path.join(ROOT, "M06_motionblur_primvar_moving", "scene.usda")).read()
    tinted = src[src.index('    def Material "tinted"'):src.index('    def Material "textured"')]
    body = '''
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }
''' + tinted + curve("tube_vertex", 4.5, f'''        color3f[] primvars:displayColor = {R2} (interpolation = "vertex")
        color3f[] primvars:displayColor.timeSamples = {{ 1: {R2}, 2: {M2}, 3: {G2} }}
''') + curve("ribbon_constant", 2.25, '''        int primvars:karma:object:curve_style = 0 (interpolation = "constant")
        color3f[] primvars:displayColor = [(0.5, 0.5, 0)] (interpolation = "constant")
        color3f[] primvars:displayColor.timeSamples = { 1: [(1, 0, 0)], 2: [(0.5, 0.5, 0)], 3: [(0, 1, 0)] }
''') + curve("tube_primvar", 0, f'''        rel material:binding = </World/tinted>
        color3f[] primvars:tint = {R2} (interpolation = "vertex")
        color3f[] primvars:tint.timeSamples = {{ 1: {R2}, 2: {M2}, 3: {G2} }}
''') + points("spheres", -2.25, '''        color3f[] primvars:displayColor = [(0.5, 0.5, 0)] (interpolation = "constant")
        color3f[] primvars:displayColor.timeSamples = { 1: [(1, 0, 0)], 2: [(0.5, 0.5, 0)], 3: [(0, 1, 0)] }
''') + points("discs", -4.5, '''        rel material:binding = </World/tinted>
        int primvars:karma:object:point_style = 0 (interpolation = "constant")
        color3f[] primvars:tint = [(0.5, 0.5, 0)] (interpolation = "vertex")
        color3f[] primvars:tint.timeSamples = { 1: [(1, 0, 0)], 2: [(0.5, 0.5, 0)], 3: [(0, 1, 0)] }
''')
    write("M06_motionblur_primvar_curves",
          "Primvars that change over the shutter on curves and points that move: red at the start of the sweep, green at its end", body)


moving_primvars_curves_points()


# 8. Primvars that change over the shutter on subdivision surfaces that move (core patch 0034): the quads of
#    M06_motionblur_primvar_moving as Catmull-Clark surfaces. Rows (y = 4.5, 1.5, -1.5, -4.5): diced by Cycles, moved by a
#    transform, constant displayColor; diced by Cycles, moved by its points, vertex displayColor; refined on the CPU
#    (`subd_motion_level` 2), moved by its points, vertex displayColor; a pentagon diced by Cycles with a float3 primvar per
#    corner the material reads (Cycles adds a centre to an n-gon).
def moving_primvars_subd():
    src = open(os.path.join(ROOT, "M06_motionblur_primvar_moving", "scene.usda")).read()
    tinted = src[src.index('    def Material "tinted"'):src.index('    def Material "textured"')]

    def quad(dx, y):
        return "[(%g, %g, 0), (%g, %g, 0), (%g, %g, 0), (%g, %g, 0)]" % (dx - 0.5, y - 0.8, dx + 0.5, y - 0.8, dx + 0.5, y + 0.8,
                                                                        dx - 0.5, y + 0.8)

    def pent(dx, y):
        pts = [(dx + 0.6 * __import__("math").sin(a * 1.2566), y + 0.9 * __import__("math").cos(a * 1.2566)) for a in range(5)]
        return "[" + ", ".join("(%.4f, %.4f, 0)" % p for p in pts) + "]"
    R4, M4, G4 = ("[" + ", ".join([c] * 4) + "]" for c in ("(1, 0, 0)", "(0.5, 0.5, 0)", "(0, 1, 0)"))
    R5, M5, G5 = ("[" + ", ".join([c] * 5) + "]" for c in ("(1, 0, 0)", "(0.5, 0.5, 0)", "(0, 1, 0)"))
    body = '''
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }
''' + tinted + f'''
    def Mesh "diced_xform" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = {quad(0, 0)}
        double3 xformOp:translate.timeSamples = {{ 1: (-4, 4.5, 0), 2: (0, 4.5, 0), 3: (4, 4.5, 0) }}
        uniform token[] xformOpOrder = ["xformOp:translate"]
        color3f[] primvars:displayColor = [(0.5, 0.5, 0)] (interpolation = "constant")
        color3f[] primvars:displayColor.timeSamples = {{ 1: [(1, 0, 0)], 2: [(0.5, 0.5, 0)], 3: [(0, 1, 0)] }}
    }}

    def Mesh "diced_points" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = {quad(0, 1.5)}
        point3f[] points.timeSamples = {{ 1: {quad(-4, 1.5)}, 2: {quad(0, 1.5)}, 3: {quad(4, 1.5)} }}
        color3f[] primvars:displayColor = {R4} (interpolation = "vertex")
        color3f[] primvars:displayColor.timeSamples = {{ 1: {R4}, 2: {M4}, 3: {G4} }}
    }}

    def Mesh "refined_points" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = {quad(0, -1.5)}
        point3f[] points.timeSamples = {{ 1: {quad(-4, -1.5)}, 2: {quad(0, -1.5)}, 3: {quad(4, -1.5)} }}
        int primvars:cycles:object:subd_motion_level = 2 (interpolation = "constant")
        color3f[] primvars:displayColor = {R4} (interpolation = "vertex")
        color3f[] primvars:displayColor.timeSamples = {{ 1: {R4}, 2: {M4}, 3: {G4} }}
    }}

    def Mesh "ngon_primvar" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        rel material:binding = </World/tinted>
        int[] faceVertexCounts = [5]
        int[] faceVertexIndices = [0, 1, 2, 3, 4]
        point3f[] points = {pent(0, 0)}
        double3 xformOp:translate.timeSamples = {{ 1: (-4, -4.5, 0), 2: (0, -4.5, 0), 3: (4, -4.5, 0) }}
        uniform token[] xformOpOrder = ["xformOp:translate"]
        color3f[] primvars:tint = {R5} (interpolation = "faceVarying")
        color3f[] primvars:tint.timeSamples = {{ 1: {R5}, 2: {M5}, 3: {G5} }}
    }}
'''
    write("M06_motionblur_primvar_subd",
          "Primvars that change over the shutter on subdivision surfaces that move: red at the start of the sweep, green at its end",
          body)


moving_primvars_subd()
