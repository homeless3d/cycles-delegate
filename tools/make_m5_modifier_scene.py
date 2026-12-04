#!/usr/bin/env python3
"""Writes M05_volume_modifiers: kma_volume with the multiple-scattering modifiers (secondarymix / secondaryanisotropy,
extinctionmodifier, contributionmodifier, modifierstartlevel) on slabs of the box VDB under a dome of 1.
Usage: python3 tools/make_m5_modifier_scene.py"""
import os

CASES = [  # name, kma_volume inputs
    ("base", {}),
    ("aniso", {"anisotropy": 0.8}),
    ("second", {"secondarymix": 0.5, "secondaryanisotropy": 0.8}),
    ("secondneg", {"anisotropy": 0.8, "secondarymix": 0.5, "secondaryanisotropy": -0.8}),
    ("contrib", {"contributionmodifier": 0.5, "modifierstartlevel": 1}),
]


def material(name, inputs):
    extra = "".join(f"                {'int' if isinstance(v, int) else 'float'} inputs:{k} = {v}\n" for k, v in inputs.items())
    return f'''        def Material "{name}"
        {{
            token outputs:volume.connect = </World/Materials/{name}/vol.outputs:out>
            def Shader "vol"
            {{
                uniform token info:id = "kma_volume"
                color3f inputs:scattering.connect = </World/Materials/{name}/scaled.outputs:out>
{extra}                token outputs:out
            }}
            def Shader "density"
            {{
                uniform token info:id = "ND_geompropvalue_float"
                string inputs:geomprop = "density"
                float outputs:out
            }}
            def Shader "scaled"
            {{
                uniform token info:id = "ND_multiply_color3FA"
                color3f inputs:in1 = (2, 2, 2)
                float inputs:in2.connect = </World/Materials/{name}/density.outputs:out>
                color3f outputs:out
            }}
        }}
'''


def volume(i, name):
    x = -4 + 2 * i
    return f'''    def Volume "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/Materials/{name}>
        rel field:density = </World/{name}/density>
        double3 xformOp:scale = (1, 1, 0.5)
        double3 xformOp:translate = ({x}, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]
        def OpenVDBAsset "density"
        {{
            asset filePath = @../M05_vdb_density/box.vdb@
            token fieldName = "density"
        }}
    }}
'''


def main():
    n = len(CASES)
    text = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# kma_volume multiple scattering modifiers: five slabs (box VDB squashed to 0.95 along z, scattering 2 * density) under a
# dome of 1. base, aniso (g 0.8), second (secondary lobe), secondneg, contrib (contributionmodifier 0.5). Volume limit 6 (Karma's default is 0, where the modifiers do nothing).
def Xform "World"
{
    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }

    def Camera "cam"
    {
        token projection = "orthographic"
        float horizontalAperture = 100
        float verticalAperture = 40
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 10)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }

    def Scope "Materials"
    {
''' + "".join(material(*c) for c in CASES) + "    }\n\n" + "".join(volume(i, c[0]) for i, c in enumerate(CASES)) + '''}

def Scope "Render"
{
    def RenderSettings "settings"
    {
        rel camera = </World/cam>
        float karma:object:volumelimit = 6
        int2 resolution = (%d, 64)
        rel products = </Render/product>
    }

    def RenderProduct "product"
    {
        token productName = "M05_volume_modifiers.exr"
        rel orderedVars = </Render/color>
    }

    def RenderVar "color"
    {
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }
}
''' % (n * 32)
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M05_volume_modifiers")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "scene.usda"), "w").write(text)


if __name__ == "__main__":
    main()
