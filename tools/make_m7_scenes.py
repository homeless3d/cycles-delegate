#!/usr/bin/env python3
"""Writes the scene.usda of the M07 test scenes (the check.py files are hand written).
Usage: python3 tools/make_m7_scenes.py [scene ...]"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m7_scene import render_block, render_var  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")

HEADER = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

'''

GREY = '''    def Scope "Materials"
    {
        def Material "grey"
        {
            token outputs:surface.connect = </World/Materials/grey/surf.outputs:surface>
            def Shader "surf"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0.5, 0.5, 0.5)
                float inputs:roughness = 1
                float inputs:ior = 1
                token outputs:surface
            }
        }
    }
'''


def camera(z=20, aperture=80):
    return f'''    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {aperture}
        float verticalAperture = {aperture}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, {z})
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
'''


def material(name, diffuse=(0.5, 0.5, 0.5), metallic=0, roughness=1, emissive=(0, 0, 0)):
    return f'''        def Material "{name}"
        {{
            token outputs:surface.connect = </World/Materials/{name}/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = ({diffuse[0]}, {diffuse[1]}, {diffuse[2]})
                color3f inputs:emissiveColor = ({emissive[0]}, {emissive[1]}, {emissive[2]})
                float inputs:metallic = {metallic}
                float inputs:roughness = {roughness}
                float inputs:ior = 1.5
                token outputs:surface
            }}
        }}
'''


def quad(name, pts, extra="", mat="grey"):
    p = ", ".join("(%g, %g, %g)" % tuple(v) for v in pts)
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [{p}]
        texCoord2f[] primvars:st = [(0, 0), (1, 0), (1, 1), (0, 1)] (interpolation = "vertex")
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/{mat}>
{extra}    }}
'''


def aov_basic():
    # Two quads, 4 px per unit. Left: facing the camera at z = 0. Right: leaning away, z = -1 - x/2
    # (normal (0.447, 0, 0.894)). A dome light of 0.5 lights both from the front only.
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + GREY
    s += quad("left", [(-4, -4, 0), (0, -4, 0), (0, 4, 0), (-4, 4, 0)])
    s += quad("right", [(0, -4, -1), (4, -4, -3), (4, 4, -3), (0, 4, -1)])
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    names = ["C", "depth", "P", "N", "UV", "primid", "albedo", "primarysamples"]
    s += render_block("M07_aov_basic", names, settings="        int karma:global:randomseed = 1\n        int cycles:samples = 16\n        bool cycles:adaptive_sampling = 0\n")
    return s


def aov_motion():
    # A 4 x 4 quad sliding 1 unit per frame in +x (and 0.5 up), seen at frame 1; 4 px per unit.
    s = HEADER.replace(")\n\n", "    startTimeCode = 1\n    endTimeCode = 1\n    timeCodesPerSecond = 24\n)\n\n", 1)
    s = s.replace('defaultPrim = "World"', 'defaultPrim = "World"', 1)
    s += "def Xform \"World\"\n{\n" + camera().replace("float focalLength = 50", "float focalLength = 50\n        double shutter:open = -0.5\n        double shutter:close = 0.5") + GREY
    s += quad("slider", [(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)],
              extra='        double3 xformOp:translate.timeSamples = {0: (-1, -0.5, 0), 1: (0, 0, 0), 2: (1, 0.5, 0)}\n'
                    '        uniform token[] xformOpOrder = ["xformOp:translate"]\n')
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    s += render_block("M07_aov_motion", ["C", "motionvectors"], settings="        int cycles:samples = 16\n")
    return s


def aov_ao():
    # A floor (z = 0) with a wall standing on it at x = 0 (z up to 4, facing -x, seen edge-on), 4 px per unit:
    # the floor next to the wall sees less sky than the floor far from it.
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + GREY
    s += quad("floor", [(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)])
    s += quad("wall", [(0, -4, 0), (0, 4, 0), (0, 4, 4), (0, -4, 4)])
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    s += render_block("M07_aov_ao", ["C", "AO"], settings="        int cycles:samples = 64\n")
    return s


def lpe():
    # 4 px per unit. Left: a 0.8 floor beside a red wall standing at x = 0 (edge-on), so it gets direct
    # light from the dome and red bounce light from the wall. Right, upper: a rough metal quad (glossy).
    # Right, lower: an emitter. A dome of 0.5 lights it all.
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + "    def Scope \"Materials\"\n    {\n"
    s += material("grey") + material("floor", (0.8, 0.8, 0.8)) + material("red", (0.8, 0.1, 0.1))
    s += material("metal", (0.9, 0.9, 0.9), metallic=1, roughness=0.4)
    s += material("glow", (0, 0, 0), emissive=(1.0, 0.5, 0.25)) + "    }\n"
    s += quad("floor", [(-4, -4, 0), (0, -4, 0), (0, 4, 0), (-4, 4, 0)], mat="floor")
    s += quad("wall", [(0, -4, 0), (0, 4, 0), (0, 4, 4), (0, -4, 4)], mat="red")
    s += quad("metal", [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)], mat="metal")
    s += quad("glow", [(0, -4, 0), (4, -4, 0), (4, 0, 0), (0, 0, 0)], mat="glow")
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    lpes = {
        "combineddiffuse": ("color3f", "color3h", "lpe", "C<RD>.*L"),
        "directdiffuse": ("color3f", "color3h", "lpe", "C<RD>L"),
        "indirectdiffuse": ("color3f", "color3h", "lpe", "C<RD>.+L"),
        "combinedglossyreflection": ("color3f", "color3h", "lpe", "C<RG>.*L"),
        "directglossyreflection": ("color3f", "color3h", "lpe", "C<RG>L"),
        "indirectglossyreflection": ("color3f", "color3h", "lpe", "C<RG>.+L"),
        "directemission": ("color3f", "color3h", "lpe", "CO"),
        "albedo": ("color3f", "color3h", "lpe", "CDA"),
        "albedoglossyreflection": ("color3f", "color3h", "lpe", "C<RG>A"),
    }
    names = ["C"] + list(lpes)
    blocks = {n: render_var(n, *lpes[n]) for n in lpes}
    s += render_block("M07_lpe", names, settings="        int cycles:samples = 256\n", var_blocks=blocks)
    return s


def lightgroups(karma_names=True):
    # A 0.5 grey floor lit by two groups of lights, 4 px per unit: a distant light (tag "key") and a dome of
    # 0.5 (tag "fill"). The lower right quad is an emitter (tag "glow") and the AOVs split the beauty by tag.
    light = "inputs:karma:light:lpetag" if karma_names else "inputs:cycles:light:lightgroup"
    prim = "primvars:karma:object:lpetag" if karma_names else "primvars:cycles:object:lightgroup"
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + "    def Scope \"Materials\"\n    {\n"
    s += material("grey") + material("glow", (0, 0, 0), emissive=(1.0, 0.5, 0.25)) + "    }\n"
    s += quad("floor", [(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)])
    s += quad("glow", [(0, -4, 1), (4, -4, 1), (4, 0, 1), (0, 0, 1)], mat="glow",
              extra=f'        string {prim} = "glow" (interpolation = "constant")\n')
    s += f'''    def DistantLight "key"
    {{
        float inputs:intensity = 10000
        string {light} = "key"
    }}
    def DomeLight "fill"
    {{
        float inputs:intensity = 0.5
        string {light} = "fill"
    }}
}}

'''
    names = {"C": None}
    blocks = {}
    for tag in ("key", "fill", "glow"):
        names["C_" + tag] = None
        blocks["C_" + tag] = render_var("C_" + tag, "color3f", "color3h", "lpe", f"C.*<L.'{tag}'>")
    s += render_block("M07_aov_lightgroups", list(names), settings="        int cycles:samples = 64\n", var_blocks=blocks)
    return s


def cryptomatte():
    # Three quads, 4 px per unit: /World/objA (x -4..-1) and /World/objB (x -1..2, partly behind objA's right edge
    # by 0.25 unit so a few pixels are shared) use material "one", /World/objC (x 2..4) uses "two".
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + "    def Scope \"Materials\"\n    {\n"
    s += material("one", (0.8, 0.2, 0.2)) + material("two", (0.2, 0.2, 0.8)) + "    }\n"
    s += quad("objA", [(-4, -4, 0.1), (-0.875, -4, 0.1), (-0.875, 4, 0.1), (-4, 4, 0.1)], mat="one")
    s += quad("objB", [(-1.125, -4, 0), (2, -4, 0), (2, 4, 0), (-1.125, 4, 0)], mat="one")
    s += quad("objC", [(2, -4, 0), (4, -4, 0), (4, 4, 0), (2, 4, 0)], mat="two")
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    crypto = "        custom bool driver:parameters:aov:karma:cryptomatte = 1\n        custom int driver:parameters:aov:karma:cryptomatterank = 6\n"
    blocks = {
        "CryptoObject": render_var("CryptoObject", "float3", "float3", "primvar", "__name", crypto),
        "CryptoMaterial": render_var("CryptoMaterial", "float3", "float3", "primvar", "__materialname", crypto),
    }
    names = ["C", "CryptoObject", "CryptoMaterial"]
    for kind in ("Object", "Material"):
        for layer in range(3):
            n = f"Crypto{kind}{layer:02d}"
            names.append(n)
            blocks[n] = render_var(n, "color4f", "color4f", "raw", "cryptomatte:" + kind.lower(),
                                   "        custom bool driver:parameters:aov:husk:channel_lower_rgb = 1\n")
    s += render_block("M07_cryptomatte", names, settings="        int cycles:samples = 64\n", var_blocks=blocks)
    return s


def denoise():
    # A 0.5 grey plane under a sphere light, 2 px per unit: the shading is smooth, so what is left
    # of the second difference between pixels is noise. 2 samples, adaptive sampling off.
    s = HEADER + "def Xform \"World\"\n{\n" + camera(aperture=160) + GREY
    s += quad("plane", [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)])
    s += '''    def SphereLight "light"
    {
        float inputs:intensity = 100
        float inputs:radius = 2
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
}

'''
    s += render_block("M07_denoise", ["C", "albedo", "N"], settings="        int cycles:samples = 2\n        bool cycles:adaptive_sampling = 0\n")
    return s


def aov_primvar():
    # Two quads (4 px per unit): "left" x -4..-1 and "right" x 1..4, with the gap showing the background.
    # Primvar AOVs: `tint` (constant colour per quad), `ramp` (a float going 0 to 1 over each quad, vertex
    # interpolation) and `st` (the texture coordinates, a float3 var).
    s = HEADER + "def Xform \"World\"\n{\n" + camera() + GREY
    s += quad("left", [(-4, -4, 0), (-1, -4, 0), (-1, 4, 0), (-4, 4, 0)], extra='''        color3f[] primvars:tint = [(1, 0, 0)] (interpolation = "constant")
        float[] primvars:ramp = [0, 1, 1, 0] (interpolation = "vertex")
''')
    s += quad("right", [(1, -4, 0), (4, -4, 0), (4, 4, 0), (1, 4, 0)], extra='''        color3f[] primvars:tint = [(0, 0.5, 1)] (interpolation = "constant")
        float[] primvars:ramp = [0, 1, 1, 0] (interpolation = "vertex")
''')
    s += '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.5
    }
}

'''
    blocks = {
        "tint": render_var("tint", "color3f", "color3f", "primvar", "tint"),
        "ramp": render_var("ramp", "float", "float", "primvar", "ramp"),
        "st": render_var("st", "float3", "half3", "primvar", "st"),
    }
    s += render_block("M07_aov_primvar", ["C", "tint", "ramp", "st"], settings="        int cycles:samples = 64\n", var_blocks=blocks)
    return s


def multichannel():
    # The geometry of M07_aov_basic with one product holding vars of every data type husk offers for the
    # delegate's buffers: color4f, float, point3f/normal3f, float3, int, with their file precisions, a
    # channel prefix and lower case colour channels.
    s = aov_basic().split("def Scope \"Render\"")[0]
    blocks = {
        "C": render_var("C", "color4f", "color4h", "lpe", "C.*[LO]"),
        "depth": render_var("depth", "float", "float", "raw", "ray:hitPz"),
        "P": render_var("P", "point3f", "point3f", "raw", "ray:hitP"),
        "N": render_var("N", "normal3f", "normal3h", "raw", "ray:hitN"),
        "UV": render_var("UV", "float3", "half3", "raw", "ray:hituv"),
        "primid": render_var("primid", "int", "int", "raw", "ray:primid"),
        "samples": render_var("samples", "int", "float", "intrinsic", "ray:pixelsamples"),
        "albedo": render_var("albedo", "color3f", "color3h", "lpe", "CDA",
                             "        custom string driver:parameters:aov:husk:channel_prefix = \"alb\"\n"
                             "        custom bool driver:parameters:aov:husk:channel_lower_rgb = 1\n"),
    }
    s += render_block("M07_multichannel_exr", list(blocks), settings="        int cycles:samples = 16\n        bool cycles:adaptive_sampling = 0\n", var_blocks=blocks)
    return s


SCENES = {"M07_multichannel_exr": multichannel, "M07_aov_primvar": aov_primvar, "M07_denoise": denoise, "M07_cryptomatte": cryptomatte, "M07_aov_lightgroups": lightgroups, "M07_lpe": lpe, "M07_aov_basic": aov_basic, "M07_aov_motion": aov_motion, "M07_aov_ao": aov_ao}

# further files of a scene: the same stage with the Cycles attribute names instead of Karma's
EXTRA = {"M07_aov_lightgroups": {"scene_cycles_names.usda": lambda: lightgroups(False)}}

if __name__ == "__main__":
    for name in sys.argv[1:] or SCENES:
        d = os.path.join(ROOT, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "scene.usda"), "w") as f:
            f.write(SCENES[name]())
        if name in EXTRA:
            for filename, make in EXTRA[name].items():
                with open(os.path.join(d, filename), "w") as f:
                    f.write(make())
        print("wrote", name)
