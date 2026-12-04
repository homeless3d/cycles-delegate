#!/usr/bin/env python3
"""Writes the scenes of the third M6 gap pass, Karma's physical lens (kma_physicallens): M06_lens_distortion (a grid of small
emitters seen through the lens; the check varies shift, OpenCV distortion, curvature and the polar_orthographic projection),
M06_lens_tilt (emitters on a tilted plane of focus) and the bokeh map image of M06_bokeh_lens (bokeh_F.png); and of the fourth,
the rest of the lens (core patch 0033): M06_lens_maps (focus, f-stop and anisotropy maps), M06_lens_tint (tint, exposure,
vignetting, tint and curvature maps), M06_lens_aberration (chromatic aberration) and M06_lens_vignetting (vignetting on every
projection). The maps are written by the checks.
Usage: tools/make_m6_lens_scenes.py   (from anywhere; writes into tests/scenes/M06_*; the checks and karma.json are by hand)"""
import os
import struct
import zlib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

RENDER = '''
def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({w}, {h})
        rel products = </Render/product>
        int cycles:samples = {spp}
        int karma:global:samplesperpixel = {spp}
        int karma:global:pathtracedsamples = {spp}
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

GLOW = '''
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
'''


def sphere(name, pos, radius):
    return f'''
    def Sphere "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        rel material:binding = </World/glow>
        double radius = {radius}
        double3 xformOp:translate = ({pos[0]:.4f}, {pos[1]:.4f}, {pos[2]:.4f})
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}'''


def scene(name, comment, mpu, camera, lens, prims, w, h, spp):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = {mpu}
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# {comment}
def Xform "World"
{{
    def Camera "cam" (prepend apiSchemas = ["MaterialBindingAPI", "KarmaCameraAPI"])
    {{
        bool karma:camera:use_lensshader = 1
        rel material:binding = </World/lens>
{camera}
        float2 clippingRange = (0.1, 10000)
    }}

    def Material "lens"
    {{
        token outputs:kma:surface.connect = </World/lens/shader.outputs:surface>
        def Shader "shader"
        {{
            uniform token info:id = "kma_physicallens"
            string inputs:lens_projection = "perspective"
{lens}
            token outputs:surface
        }}
    }}
{GLOW}{"".join(prims)}
}}
{RENDER.format(w=w, h=h, spp=spp, name=name)}''')


# 1. A 5 x 5 grid of small emitters 10 units in front of a 25 mm lens (36 x 24 mm, so 133 px focal length on 192 x 128): the
#    check moves the lens (shift, OpenCV distortion, curvature, the polar_orthographic projection) and compares where each emitter
#    lands with Karma 22. Karma needs a focus distance even without depth of field (lens.h scales the ray by it).
scene("M06_lens_distortion",
      "kma_physicallens geometry: a grid of small emitters through a 25 mm lens; the check varies shift, distortion, curvature and projection",
      1, '''        float horizontalAperture = 36
        float verticalAperture = 24
        float focalLength = 25
        float focusDistance = 10''', "", [sphere(f"s{i}{j}", (x, y, -10), 0.12) for i, x in enumerate((-6, -3, 0, 3, 6))
                                          for j, y in enumerate((-4, -2, 0, 2, 4))], 192, 128, 64)

# 2. A tilted plane of focus: a 50 mm f/0.5 lens focused at 50 cm with tiltx 40 degrees (lens.h: the focus distance along a ray
#    scales by -n.z / dot(n, I), n = (sin 40, 0, cos 40)). Three emitters lie on that plane (sharp), three on the untilted one.
#    Karma 22 has no depth of field through the lens unless `bokeh_shape` is authored.
TILT = 40.0


def tilted_depth(a):
    import math
    n = (math.sin(math.radians(TILT)), math.cos(math.radians(TILT)))
    return 50.0 * n[1] / (n[1] - n[0] * a)


emitters = []
for k, a in enumerate((-0.3, 0.0, 0.3)):
    z = tilted_depth(a)
    emitters.append(sphere(f"on{k}", (a * z, 6, -z), 0.25))
    emitters.append(sphere(f"off{k}", (a * 50, -6, -50), 0.25))
scene("M06_lens_tilt",
      "kma_physicallens tilt: emitters on a plane of focus tilted 40 degrees (top row) and on the untilted one (bottom row), 50 mm f/0.5",
      0.01, '''        float horizontalAperture = 36
        float verticalAperture = 24
        float focalLength = 50
        float fStop = 0.5
        float focusDistance = 50''', f"            float inputs:tiltx = {TILT}\n            string inputs:bokeh_shape = \"circle\"",
      emitters, 192, 128, 256)


# 3. Lens maps with depth of field (core patch 0033): the emitters of M06_lens_tilt through the untilted lens focused at 40 cm, so
#    every spot blurs; the check adds a focus map, an f-stop map (also with the camera's fStop 0) and an anisotropy map.
scene("M06_lens_maps",
      "kma_physicallens maps: the emitters of M06_lens_tilt, untilted and focused at 40 cm; the check varies the focus, f-stop and anisotropy maps",
      0.01, '''        float horizontalAperture = 36
        float verticalAperture = 24
        float focalLength = 50
        float fStop = 0.5
        float focusDistance = 40''', '            string inputs:bokeh_shape = "circle"', emitters, 192, 128, 256)

CARD = '''
    def Mesh "card" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/dim>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-40, -30, -30), (40, -30, -30), (40, 30, -30), (-40, 30, -30)]
        uniform token subdivisionScheme = "none"
    }

    def Material "dim"
    {
        token outputs:surface.connect = </World/dim/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor = (0.25, 0.25, 0.25)
            token outputs:surface
        }
    }'''
GRID = [sphere(f"s{i}{j}", (x, y, -10), 0.12) for i, x in enumerate((-6, -3, 0, 3, 6)) for j, y in enumerate((-4, -2, 0, 2, 4))]
LENS25 = '''        float horizontalAperture = 36
        float verticalAperture = 24
        float focalLength = 25
        float focusDistance = 10'''

# 4. The lens tint (core patch 0033): the emitters of M06_lens_distortion before a card of emission 0.25; the check varies the
#    exposure, intensity, tint, vignetting, the tint map and the curvature map against Karma 22.
scene("M06_lens_tint",
      "kma_physicallens tint: a grid of small emitters before a dim card through a 25 mm lens; the check varies exposure, intensity, tint, vignetting and the maps",
      1, LENS25, "", GRID + [CARD], 192, 128, 64)

# 5. Chromatic aberration (core patch 0033): the same grid without the card, many samples: a wavelength per camera ray.
scene("M06_lens_aberration",
      "kma_physicallens chromatic aberration: a grid of small emitters through a 25 mm lens; the check varies aberration, its ramp and curvature",
      1, LENS25, "            float inputs:aberration = 0.05", GRID, 192, 128, 512)

# 6. Vignetting on every projection of the lens (core patch 0033): inside a big emissive sphere, through the 25 mm lens; the check
#    renders the polar lenses and compares each image with vignetting over the one without with Karma 22's.
SKY = '''
    def Sphere "sky" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/glow>
        double radius = 1000
        uniform bool doubleSided = 1
    }'''
scene("M06_lens_vignetting",
      "kma_physicallens vignetting: inside an emissive sphere through a 25 mm lens; the check varies the projection",
      1, LENS25, "            float inputs:vignetting = 1.5", [SKY], 192, 128, 16)

# 7. The bokeh map of M06_bokeh_lens: an F of 32 x 32 texels (white on black, 8 bit grey PNG), which shows any flip or turn.
def png(path, rows):
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 0, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


F = [[255 if (6 <= x < 12 and 4 <= y < 28) or (12 <= x < 26 and 4 <= y < 10) or (12 <= x < 21 and 14 <= y < 19) else 0
      for x in range(32)] for y in range(32)]
png(os.path.join(ROOT, "M06_bokeh_lens", "bokeh_F.png"), F)
