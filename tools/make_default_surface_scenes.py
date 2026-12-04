#!/usr/bin/env python3
"""Writes tests/scenes/M03_default_surface_phong (scene.usda and check.py).

Prims without a material, quads turned 0 to 66 degrees about the vertical axis in two columns (displayColor 0 and none), seen head on by an
orthographic camera, lit by a dome of 0.25 and two distant lights of 5000 from 40 and 120 degrees in the XZ plane. The gloss of Karma's default
surface is a Phong lobe (exponent 5, no light cosine, albedo 1/30) about the mirror direction, so the turned quads see the two lights at every angle
from the lobe's axis; the black column is all gloss, the other one 0.4 of diffuse and the gloss.
karma.json holds Karma 22's values: RENDERER=BRAY_HdKarma tests/run_test.sh M03_default_surface_phong /opt/hfs22.0
"""
import math
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", "M03_default_surface_phong")
TILTS = list(range(0, 67, 6))
CELL, PX = 2.5, 16  # a cell of 2.5 units, 16 px per unit
W, H = 128, int(CELL * PX * len(TILTS))


def quad(name, x, y, deg, black):
    half = max(0.9, 0.5 / math.cos(math.radians(deg)))
    color = '        color3f[] primvars:displayColor = [(0, 0, 0)] (interpolation = "constant")\n' if black else ""
    return (f'    def Mesh "{name}"\n    {{\n        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n'
            f"        point3f[] points = [({-half:.4f}, -0.9, 0), ({half:.4f}, -0.9, 0), ({half:.4f}, 0.9, 0), ({-half:.4f}, 0.9, 0)]\n{color}"
            f"        double3 xformOp:translate = ({x}, {y}, 0)\n        double3 xformOp:rotateXYZ = (0, {deg}, 0)\n"
            '        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]\n    }\n')


def scene():
    body = ['    def Camera "cam"\n    {\n        token projection = "orthographic"\n'
            f"        float horizontalAperture = {W / PX * 10}\n        float verticalAperture = {H / PX * 10}\n        float focalLength = 50\n"
            "        double3 xformOp:translate = (0, 0, 20)\n        uniform token[] xformOpOrder = [\"xformOp:translate\"]\n    }\n",
            '    def DomeLight "dome"\n    {\n        float inputs:intensity = 0.25\n    }\n']
    for i, a in enumerate((40, 120)):
        body.append(f'    def DistantLight "sun{i}"\n    {{\n        float inputs:intensity = 5000\n        double3 xformOp:rotateXYZ = (0, {a}, 0)\n'
                    '        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]\n    }\n')
    for i, t in enumerate(TILTS):
        y = (len(TILTS) - 1) / 2 * CELL - i * CELL
        body.append(quad(f"black{t}", -3, y, t, True))
        body.append(quad(f"none{t}", 3, y, t, False))
    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# Karma's default surface under two distant lights (40 and 120 degrees) and a dome: quads turned 0 to 66 degrees, displayColor 0 (left) and none
# (right). The gloss is a Phong lobe: exponent 5, no light cosine, albedo 1/30. check.py compares with values measured with Karma 22.
def Xform "World"
{{
{"".join(body)}}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int karma:global:pathtracedsamples = 1024
        int karma:global:samplesperpixel = 1024
        int samples = 512
        int2 resolution = ({W}, {H})
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "M03_default_surface_phong.exr"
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


CHECK = '''# hython check: the gloss of Karma's default surface against Karma 22 (karma.json, recorded with
# RENDERER=BRAY_HdKarma tests/run_test.sh M03_default_surface_phong /opt/hfs22.0). Quads turned 0 to 66 degrees, displayColor 0 (all gloss) and none
# (0.4 of diffuse and the gloss), under a dome of 0.25 and distant lights from 40 and 120 degrees: the mean of the centre of each quad. The gloss is
# a Phong lobe (exponent 5, no cosine of the light, albedo 1/30) in the delegate; the multiple-scattering GGX it replaced (roughness 0.555, colour
# 0.037) is off by 0.0021 on average and 0.0083 at most in the black column here (0.0003 and 0.0016 with the Phong), outside the limits below. The black column is also compared with the lobe's formula.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

TILTS = list(range(0, 67, 6))
CELL, PX = 40, 16
ref = karmaref.Reference(HERE, block=1, mean=0.001, largest=0.003)
img = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert img.shape[:2] == (CELL * len(TILTS), 128), img.shape


def centre(column, i):
    cx, cy = 64 + column * 48, CELL * i + CELL // 2
    return img[cy - 5:cy + 5, cx - 5:cx + 5, :3].reshape(-1, 3).mean(0)


black = np.array([centre(-1, i) for i in range(len(TILTS))])
none = np.array([centre(1, i) for i in range(len(TILTS))])
ref.check("black", black[None])
# Karma's own noise on the lit white quads is about 0.003 (dome and sun samples), so this column only guards the diffuse part and the sum
ref.check("none", none[None], mean=0.004, largest=0.009)
def dome_albedo(t):
    """Albedo of the lobe (exponent 5, normalised to 1) of a quad turned t degrees, seen head on, over the hemisphere above it."""
    N = np.array([math.sin(math.radians(t)), 0, math.cos(math.radians(t))])
    R = 2 * N[2] * N - np.array([0, 0, 1.0])
    th = (np.arange(600) + 0.5) / 600 * math.pi / 2
    ph = (np.arange(480) + 0.5) / 480 * 2 * math.pi
    T = np.cross(N, [0, 1, 0]); T /= np.linalg.norm(T)
    B = np.cross(N, T)
    s, c = np.sin(th)[:, None], np.cos(th)[:, None]
    wo = (s * np.cos(ph))[..., None] * T + (s * np.sin(ph))[..., None] * B + c[..., None] * N
    cos = wo @ R
    return float((np.where(cos > 0, cos, 0) ** 5 * 6 / (2 * math.pi) * s).sum() * (math.pi / 2 / 600) * (2 * math.pi / 480))


if not ref.recording:
    # the black column is all gloss: albedo 1/30 under the dome of 0.25, and for each sun (irradiance E = 0.3354: 0.6708 measured with Karma for
    # 10 000 and the default angle of a light) the lobe 6 / 2 pi cos^5 of the angle between the mirror direction and the light, without its cosine
    E = 0.3354
    for i, t in enumerate(TILTS):
        N = np.array([math.sin(math.radians(t)), 0, math.cos(math.radians(t))])
        R = 2 * N[2] * N - np.array([0, 0, 1.0])
        want = 0.25 * dome_albedo(t) / 30
        for a in (40, 120):
            L = np.array([math.sin(math.radians(a)), 0, math.cos(math.radians(a))])
            if N @ L > 0 and R @ L > 0:
                want += E * 6 / (2 * math.pi) * (R @ L) ** 5 / 30
        assert abs(black[i, 0] - want) < 0.0015, (t, black[i], want)
ref.finish()
print("M03_default_surface_phong OK")
'''

if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    open(os.path.join(ROOT, "scene.usda"), "w").write(scene())
    open(os.path.join(ROOT, "check.py"), "w").write(CHECK)
    print("wrote", ROOT, W, H)
