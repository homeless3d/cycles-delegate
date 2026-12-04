# SPDX-License-Identifier: Apache-2.0
"""Regression scenes of the hair and feathers QA campaign, written as plain usda text.

    python3 tools/make_hair_qa_scenes.py [scene...]

M09_hair_uniform_primvars: 2000 cubic curves with 64 keys per segment (`cycles:object:curve_samples`) and eight uniform colour
primvars, one of which (`c0`: red on the left half, green on the right) is the emission of their material. Uniform primvars of round
curves are kept per curve in Cycles; expanded to every one of the 898 000 keys they took 16 bytes a key each (on the device only
the one a shader reads). check.py reads the colours and the device's peak memory from the EXR header.
"""
import os
import random
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

HEADER = """#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 1
    endTimeCode = 1
)

"""

RENDER = """def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = (192, 64)
        rel products = </Render/product>
        int cycles:samples = {samples}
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
"""


def fmt(v):
    return "(" + ", ".join(f"{x:.4g}" for x in v) + ")"


def uniform_primvars():
    name = "M09_hair_uniform_primvars"
    rng = random.Random(5)
    cols, rows = 100, 20
    points, roots = [], []
    for r in range(rows):
        for c in range(cols):
            x = -5.5 + 11.0 * (c + 0.5) / cols
            y = -1.7 + 3.4 * r / rows
            roots.append(x)
            for k in range(6):
                points.append((x + 0.03 * ((k % 2) * 2 - 1), y + 0.03 * k, 0.0))
    n = rows * cols
    out = [HEADER]
    out.append("# Eight uniform colour primvars on 2000 cubic curves of 64 keys a segment; c0 (red left, green right) is the\n"
               "# emission. Kept per curve in Cycles: check.py reads the colours and the device peak memory (EXR header).\n")
    out.append("""def Xform "World"
{
    # No light at all would make husk add a headlight: the dome is there, dark, and the strands show their emission only
    def DomeLight "dark"
    {
        float inputs:intensity = 0
    }
    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 40
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def Material "emit"
    {
        token outputs:surface.connect = </World/emit/s.outputs:surface>
        def Shader "s"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor.connect = </World/emit/c0.outputs:result>
            token outputs:surface
        }
        def Shader "c0"
        {
            uniform token info:id = "UsdPrimvarReader_float3"
            token inputs:varname = "c0"
            float3 outputs:result
        }
    }
    def BasisCurves "fur" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/emit>
        uniform token type = "cubic"
        uniform token basis = "bspline"
        uniform token wrap = "pinned"
""")
    out.append(f"        int[] curveVertexCounts = [{', '.join(['6'] * n)}]\n")
    out.append(f"        point3f[] points = [{', '.join(fmt(p) for p in points)}]\n")
    out.append("        float[] widths = [0.08] (interpolation = \"constant\")\n")
    out.append("        int primvars:cycles:object:curve_samples = 64 (interpolation = \"constant\")\n")
    c0 = [(1, 0, 0) if x < 0 else (0, 1, 0) for x in roots]
    out.append(f"        color3f[] primvars:c0 = [{', '.join(fmt(c) for c in c0)}] (interpolation = \"uniform\")\n")
    for m in range(1, 8):
        values = [(rng.random(), rng.random(), rng.random()) for _ in range(n)]
        out.append(f"        color3f[] primvars:c{m} = [{', '.join(fmt(v) for v in values)}] (interpolation = \"uniform\")\n")
    out.append("    }\n}\n\n")
    out.append(RENDER.format(name=name, samples=4))
    path = os.path.join(ROOT, name)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "scene.usda"), "w") as f:
        f.write("".join(out))
    print("wrote", name)


def ribbon_memory():
    """M09_hair_ribbon_memory: 1000 camera-facing ribbons (curve_style 0) of cubic curves with 64 keys a segment and a vertex
    displayColor, red on the left half, green on the right"""
    name = "M09_hair_ribbon_memory"
    cols, rows = 100, 10
    points, colors = [], []
    for r in range(rows):
        for c in range(cols):
            x = -5.5 + 11.0 * (c + 0.5) / cols
            y = -1.7 + 3.4 * r / rows
            for k in range(6):
                points.append((x + 0.03 * ((k % 2) * 2 - 1), y + 0.06 * k, 0.0))
                colors.append((1, 0, 0) if x < 0 else (0, 1, 0))
    n = rows * cols
    out = [HEADER]
    out.append("# Camera-facing ribbons (curve_style 0) of 1000 pinned B-splines with 64 keys a segment and a vertex displayColor (red\n"
               "# left, green right). The ribbon mesh keeps its vertex normals, colours and primvars per vertex: check.py reads the\n"
               "# colours and the device peak memory (EXR header), which with every triangle corner unwelded was several times larger.\n")
    out.append("""def Xform "World"
{
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }
    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 120
        float verticalAperture = 40
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
    def BasisCurves "fur"
    {
        uniform token type = "cubic"
        uniform token basis = "bspline"
        uniform token wrap = "pinned"
""")
    out.append(f"        int[] curveVertexCounts = [{', '.join(['6'] * n)}]\n")
    out.append(f"        point3f[] points = [{', '.join(fmt(p) for p in points)}]\n")
    out.append("        float[] widths = [0.08] (interpolation = \"constant\")\n")
    out.append(f"        color3f[] primvars:displayColor = [{', '.join(fmt(c) for c in colors)}] (interpolation = \"vertex\")\n")
    out.append("        int primvars:cycles:object:curve_samples = 64 (interpolation = \"constant\")\n")
    out.append("        int primvars:karma:object:curve_style = 0 (interpolation = \"constant\")\n")
    out.append("    }\n}\n\n")
    out.append(RENDER.format(name=name, samples=4))
    path = os.path.join(ROOT, name)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "scene.usda"), "w") as f:
        f.write("".join(out))
    print("wrote", name)


SCENES = {"M09_hair_uniform_primvars": uniform_primvars, "M09_hair_ribbon_memory": ribbon_memory}

if __name__ == "__main__":
    for s in sys.argv[1:] or SCENES:
        SCENES[s]()
