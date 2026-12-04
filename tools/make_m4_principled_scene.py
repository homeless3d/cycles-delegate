#!/usr/bin/env python3
"""Writes M04_principled_sweep: standard_surface spheres (coat, sheen, subsurface, specular, metal, rough) under a dome of 1
and a distant light, to compare Cycles' Principled BSDF with Karma. check.py is by hand (Karma 22 values).
Usage: python3 tools/make_m4_principled_scene.py"""
import os

BASE = {"base": 1, "base_color": (0.8, 0.2, 0.2), "specular": 0}
CASES = [
    ("diffuse", {}),
    ("coat1", {"coat": 1, "coat_roughness": 0.0}),
    ("coat05", {"coat": 0.5, "coat_roughness": 0.0}),
    ("coat1r", {"coat": 1, "coat_roughness": 0.5}),
    ("coatcol", {"coat": 1, "coat_roughness": 0.0, "coat_color": (1, 0.5, 0.5)}),
    ("sheen1", {"sheen": 1, "sheen_color": (1, 1, 1), "sheen_roughness": 0.3}),
    ("sheen05", {"sheen": 0.5, "sheen_color": (1, 1, 1), "sheen_roughness": 0.3}),
    ("sheencol", {"sheen": 1, "sheen_color": (1, 0.5, 0), "sheen_roughness": 0.3}),
    ("sss1", {"subsurface": 1, "subsurface_color": (0.8, 0.2, 0.2), "subsurface_radius": (1.0, 0.5, 0.25), "subsurface_scale": 0.3}),
    ("sss05", {"subsurface": 0.5, "subsurface_color": (0.8, 0.2, 0.2), "subsurface_radius": (1.0, 0.5, 0.25), "subsurface_scale": 0.3}),
    ("spec", {"specular": 1, "specular_roughness": 0.3}),
    ("metal", {"metalness": 1, "specular": 1, "specular_roughness": 0.3, "base_color": (0.9, 0.7, 0.3)}),
]


def val(v):
    return "(" + ", ".join(str(x) for x in v) + ")" if isinstance(v, tuple) else str(v)


def typ(v):
    return "color3f" if isinstance(v, tuple) else "float"


def main():
    cols = 6
    rows = (len(CASES) + cols - 1) // cols
    L = ['#usda 1.0', '(', '    defaultPrim = "World"', '    metersPerUnit = 1', '    upAxis = "Y"',
         '    renderSettingsPrimPath = "/Render/settings"', ')', '',
         "# standard_surface spheres (base red 0.8 0.2 0.2, specular 0 unless varied) under a dome of 1 and a distant light:",
         "# coat, sheen and subsurface of Cycles' Principled BSDF against Karma.", 'def Xform "World"', '{',
         '    def DomeLight "dome"', '    {', '        float inputs:intensity = 1', '    }', '',
         '    def DistantLight "sun"', '    {', '        float inputs:intensity = 5000',
         '        float3 xformOp:rotateXYZ = (-30, 30, 0)', '        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]', '    }', '',
         '    def Camera "cam"', '    {', '        token projection = "orthographic"',
         f'        float horizontalAperture = {cols * 25}', f'        float verticalAperture = {rows * 25}', '        float focalLength = 50',
         '        double3 xformOp:translate = (0, 0, 20)', '        uniform token[] xformOpOrder = ["xformOp:translate"]', '    }', '',
         '    def Scope "Materials"', '    {']
    for name, extra in CASES:
        params = dict(BASE)
        params.update(extra)
        L += [f'        def Material "{name}"', '        {',
              f'            token outputs:mtlx:surface.connect = </World/Materials/{name}/ss.outputs:out>',
              '            def Shader "ss"', '            {', '                uniform token info:id = "ND_standard_surface_surfaceshader"']
        L += [f'                {typ(v)} inputs:{k} = {val(v)}' for k, v in params.items()]
        L += ['                token outputs:out', '            }', '        }']
    L += ['    }', '']
    for i, (name, _) in enumerate(CASES):
        x = -2.5 * (cols - 1) + 5 * (i % cols)
        y = 2.5 * (rows - 1) - 5 * (i // cols)
        L += [f'    def Sphere "{name}" (', '        prepend apiSchemas = ["MaterialBindingAPI"]', '    )', '    {',
              '        double radius = 2', f'        rel material:binding = </World/Materials/{name}>',
              f'        double3 xformOp:translate = ({x}, {y}, 0)', '        uniform token[] xformOpOrder = ["xformOp:translate"]', '    }']
    w, h = cols * 40, rows * 40
    L += ['}', '', 'def Scope "Render"', '{', '    def RenderSettings "settings"', '    {', '        rel camera = </World/cam>',
          f'        int2 resolution = ({w}, {h})', '        rel products = </Render/product>', '    }', '',
          '    def RenderProduct "product"', '    {', '        token productName = "M04_principled_sweep.exr"',
          '        rel orderedVars = </Render/color>', '    }', '', '    def RenderVar "color"', '    {',
          '        uniform token dataType = "color4f"', '        uniform string sourceName = "color"',
          '        uniform token sourceType = "raw"', '        string driver:parameters:aov:husk:name = "color"', '    }', '}', '']
    d = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes", "M04_principled_sweep")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "scene.usda"), "w").write("\n".join(L))


if __name__ == "__main__":
    main()
