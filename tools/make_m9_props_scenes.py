#!/usr/bin/env python3
"""Writes the scene.usda of the M09 object-property test scenes (shadow catcher, holdout, matte, per-ray
visibility); the check.py files are hand written. Usage: python3 tools/make_m9_props_scenes.py [scene ...]

All scenes look at the same stage from a tilted perspective camera: a ground plane at y = 0, a sun and a dome
light, and a few objects on the ground. The test objects carry the Karma attribute (the aliases the native Karma
LOPs author) or the Cycles one, as the scene's comment says. Regions the checks read are fractions of the image.

`M09_background_plate/plate_material.usda` is the material the Karma Background Plate LOP authors (Houdini 22,
`backgroundplate` node, exported from the stage with the customData and the Cube removed); it is data, not generated."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m7_scene import render_var  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "tests", "scenes")

HEAD = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 1
    endTimeCode = 1
)
'''

CAM = '''    def Camera "cam"
    {
        float focalLength = 35
        float horizontalAperture = 36
        float verticalAperture = 27
        matrix4d xformOp:transform = ( (1,0,0,0), (0,0.94,-0.342,0), (0,0.342,0.94,0), (0,4,10,1) )
        uniform token[] xformOpOrder = ["xformOp:transform"]
    }
'''
SUN = '''    def DistantLight "sun"
    {
        float inputs:intensity = 15000
        float inputs:angle = 1
        matrix4d xformOp:transform = ( (0.7071,0,0.7071,0), (0.5,0.7071,-0.5,0), (-0.5,0.7071,0.5,0), (0,0,0,1) )
        uniform token[] xformOpOrder = ["xformOp:transform"]
    }
'''
def sun_towards(direction):
    """A copy of SUN shining along `direction` (the light looks down its own -Z)."""
    import math
    n = math.sqrt(sum(c * c for c in direction))
    z = tuple(-c / n for c in direction)
    y = (z[1], -z[0], 0.0)  # perpendicular to z, in the xy plane
    ny = math.hypot(y[0], y[1])
    y = tuple(c / ny for c in y)
    x = (y[1] * z[2] - y[2] * z[1], y[2] * z[0] - y[0] * z[2], y[0] * z[1] - y[1] * z[0])
    rows = ",".join("(%.4f,%.4f,%.4f,0)" % r for r in (x, y, z))
    return SUN.replace("( (0.7071,0,0.7071,0), (0.5,0.7071,-0.5,0), (-0.5,0.7071,0.5,0)", "( " + rows).replace(", (0,0,0,1) )", ",(0,0,0,1) )")


# a sun low on the left and in front: every shadow falls to the right and back along the floor
SIDE_SUN = sun_towards((0.6, -0.7, -0.4))
DOME = '''    def DomeLight "dome"
    {
        float inputs:intensity = 0.4
    }
'''
PLANE = "[(-6,0,-6),(6,0,-6),(6,0,6),(-6,0,6)]"
C = ("C", "color4f", "color4h", "lpe", "C.*[LO]")


def render_block(vars_, spp=64, res=(128, 96)):
    paths = ", ".join(f"</Render/{v[0]}>" for v in vars_)
    out = f'''def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({res[0]}, {res[1]})
        rel products = </Render/product>
        int cycles:samples = {spp}
        bool cycles:adaptive_sampling = 0
        int karma:global:randomseed = 1
    }}
    def RenderProduct "product"
    {{
        token productName = "out.exr"
        rel orderedVars = [{paths}]
    }}
'''
    for v in vars_:
        out += render_var(v[0], *v[1:])
    return out + "}\n"


def preview(name, color, rough=1.0, metal=0.0, emit=None):
    e = f"color3f inputs:emissiveColor = {emit}" if emit else ""
    return f'''        def Material "{name}"
        {{
            token outputs:surface.connect = </World/M/{name}/s.outputs:surface>
            def Shader "s"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = {color}
                float inputs:roughness = {rough}
                float inputs:metallic = {metal}
                float inputs:ior = 1.5
                {e}
                token outputs:surface
            }}
        }}
'''


def mtlx_glass(name):
    return f'''        def Material "{name}"
        {{
            token outputs:mtlx:surface.connect = </World/M/{name}/ss.outputs:out>
            def Shader "ss"
            {{
                uniform token info:id = "ND_standard_surface_surfaceshader"
                float inputs:base = 1
                float inputs:specular = 1
                float inputs:transmission = 1
                token outputs:out
            }}
        }}
'''


def materials(*mats):
    return '    def Scope "M"\n    {\n' + "".join(mats) + "    }\n"


def quad(name, pts, mat, extra=""):
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = {pts}
        uniform token subdivisionScheme = "none"
        rel material:binding = {'<' + mat + '>' if mat.startswith('/') else '</World/M/' + mat + '>'}
{extra}    }}
'''


def sphere(name, c, r, mat, extra=""):
    return f'''    def Sphere "{name}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        double radius = {r}
        rel material:binding = </World/M/{mat}>
        double3 xformOp:translate = {c}
        uniform token[] xformOpOrder = ["xformOp:translate"]
{extra}    }}
'''


def cyc(attr, value, kind="string"):
    return f'        {kind} primvars:cycles:object:{attr} = {value} (interpolation = "constant")\n'


def karma(attr, value, kind="string"):
    return f'        {kind} primvars:karma:object:{attr} = {value} (interpolation = "constant")\n'


def world(*parts):
    return "def Xform \"World\"\n{\n" + "".join(parts) + "}\n\n"


# --- 1. Holdout / shadow catcher ---------------------------------------------------------------------------------

CAM_CATCHER = CAM.replace("focalLength = 35", "focalLength = 60")


def catcher_world(ground_extra, mat="grey", ground_mat_override=None, lights=SUN + DOME):
    return world(
        CAM_CATCHER,
        materials(preview("grey", "(0.5,0.5,0.5)"), preview("red", "(0.8,0.1,0.1)"),
                  preview("mirror", "(0.9,0.9,0.9)", rough=0.0, metal=1.0), ground_mat_override or ""),
        quad("ground", PLANE, mat, ground_extra),
        sphere("ball", "(-1.5,1,0)", 1, "red"),
        sphere("chrome", "(1.6,1,0)", 1, "mirror"),
        lights)


SHADOW_VAR = ("shadow", "color3f", "color3h", "lpe", "holdouts;shadow;CDL")


def shadow_catcher():
    # Ground with Holdout Mode shadow_catcher (the Cycles attribute), a red ball and a chrome ball, sun and dome.
    # check.py renders the same scene with the mode off and with cycles:shadow_catcher_alpha.
    return (HEAD + "\n# Shadow catcher ground (primvars:cycles:object:holdout_mode) under a red ball and a chrome ball.\n" +
            catcher_world(cyc("holdout_mode", '"shadow_catcher"')) + render_block([C, SHADOW_VAR]))


def illuminate_holdouts():
    # Karma's Background holdout ground (holdoutmode 2) with Illuminate Background Holdout on the sun (the Karma attribute).
    # check.py renders the variants: no light, the dome only, both, and the Cycles name of the toggle.
    sun = SUN.replace("float inputs:intensity = 15000\n", "float inputs:intensity = 15000\n        bool inputs:karma:light:illumbackground = 1\n")
    return (HEAD + "\n# Background holdout ground (primvars:karma:object:holdoutmode 2) under a red ball and a chrome ball; the sun illuminates holdouts.\n" +
            catcher_world(karma("holdoutmode", "2", "int"), lights=sun + DOME) + render_block([C, SHADOW_VAR], spp=128))


def holdout_matte():
    # The same scene with the ground as a matte; depth and N must not change.
    depth = ("depth", "float", "float", "raw", "ray:hitPz")
    normal = ("N", "normal3f", "normal3f", "raw", "ray:hitN")
    return (HEAD + "\n# Matte ground (primvars:cycles:object:holdout_mode = matte).\n" +
            catcher_world(cyc("holdout_mode", '"matte"')) + render_block([C, depth, normal]))


def shadow_catcher_lop():
    # What the Karma Shadow Catcher LOP authors (Houdini 22, Blocks Lighting off): Karma's holdout mode 2, render
    # visibility `primary`, and a MaterialX standard surface with specular 0 on outputs:kma:surface only.
    mat = '''        def Material "shadow_catcher_mtl"
        {
            token outputs:kma:surface.connect = </World/M/shadow_catcher_mtl/mtlxstandard_surface.outputs:out>
            def Shader "mtlxstandard_surface"
            {
                uniform token info:id = "ND_standard_surface_surfaceshader"
                float inputs:base = 1
                color3f inputs:base_color = (0.5, 0.5, 0.5)
                float inputs:specular = 0
                token outputs:out
            }
        }
'''
    extra = karma("holdoutmode", "2", "int") + karma("rendervisibility", '"primary"')
    return (HEAD + "\n# The Karma Shadow Catcher LOP's attributes on the ground.\n" +
            catcher_world(extra, mat="shadow_catcher_mtl", ground_mat_override=mat) + render_block([C, SHADOW_VAR]))


def background_plate():
    # What the Karma Background Plate LOP authors: holdout mode 2, its material (karma_mtlx_ray_import nodes the
    # delegate does not translate), karma:global:use_background and background_iprfilter, and the holdout_shadow /
    # holdout_diffuse render vars. The plate image itself is composited by Karma's IPR filter, not by Cycles.
    hvar = lambda name, src: f'''    def RenderVar "{name}" (
        apiSchemas = ["HuskRenderVarAPI"]
    )
    {{
        uniform token dataType = "color3f"
        string driver:parameters:aov:husk:channel_prefix = "{name}s"
        token driver:parameters:aov:husk:format = "color3h"
        string driver:parameters:aov:husk:name = "{name}s"
        uniform string sourceName = "{src}"
        uniform token sourceType = "lpe"
    }}
'''
    world_text = world(
        CAM_CATCHER,
        materials(preview("grey", "(0.5,0.5,0.5)"), preview("red", "(0.8,0.1,0.1)"),
                  preview("mirror", "(0.9,0.9,0.9)", rough=0.0, metal=1.0)),
        quad("ground", PLANE, "/materials/background", karma("holdoutmode", "2", "int")),
        sphere("ball", "(-1.5,1,0)", 1, "red"), sphere("chrome", "(1.6,1,0)", 1, "mirror"), SUN + DOME)
    block = render_block([C], spp=64)
    block = block.replace("        int karma:global:randomseed = 1\n", '''        int karma:global:randomseed = 1
        token karma:global:use_background = "Auto"
        string karma:global:background_iprfilter = '["background", {"destination": "C", "foreground": "C", "shadows": "holdout_shadows", "backgroundfile": "", "backgroundscale": [1.0, 1.0], "backgroundtranslate": [0.0, 0.0], "extras": "holdout_diffuse"}]'
''')
    block = block.replace("rel orderedVars = [</Render/C>]", "rel orderedVars = [</Render/C>, </Render/holdout_shadow>, </Render/holdout_diffuse>]")
    block = block.rstrip()[:-1] + hvar("holdout_shadow", "holdouts;shadow;CDL") + hvar("holdout_diffuse", "holdouts;CD.+L") + "}\n"
    head = HEAD.replace('startTimeCode = 1', 'startTimeCode = 1\n    subLayers = [@./plate_material.usda@]', 1)
    return head + "\n# The Karma Background Plate LOP's material and render settings on a holdout ground.\n" + world_text + block


# --- 2. Per-ray visibility ---------------------------------------------------------------------------------------

def visibility_world(test_extra):
    return world(
        CAM,
        materials(preview("grey", "(0.6,0.6,0.6)"), preview("green", "(0.05,0.8,0.05)"),
                  preview("mirror", "(0.9,0.9,0.9)", rough=0.0, metal=1.0)),
        quad("floor", PLANE, "grey"),
        quad("mirrorwall", "[(0.5,0,-3),(5,0,-1.5),(5,4,-1.5),(0.5,4,-3)]", "mirror"),
        quad("wall", "[(-5,0,-3),(-0.5,0,-3),(-0.5,4,-3),(-5,4,-3)]", "grey"),
        sphere("test", "(0,1.2,0)", 1.2, "green", test_extra),
        SUN, DOME)


def ray_visibility():
    # A green sphere over a floor, next to a mirror wall. check.py renders it once per Karma visibility expression
    # (the Karma attribute, so the alias is what is tested) and compares ray by ray with the default render.
    return (HEAD + "\n# Green test sphere: seen by the camera, in the mirror, casting a shadow and bleeding green light on the floor.\n" +
            visibility_world("") + render_block([C], spp=96))


def ray_visibility_refract():
    # The sphere behind a glass pane (transmission 1, base 1, specular 1).
    w = world(
        CAM,
        materials(preview("grey", "(0.6,0.6,0.6)"), preview("green", "(0.05,0.8,0.05)"), mtlx_glass("glass")),
        quad("floor", PLANE, "grey"),
        quad("pane", "[(-3.5,0,2.5),(0,0,2.5),(0,3.5,2.5),(-3.5,3.5,2.5)]", "glass"),
        sphere("test", "(-1.5,1.2,0)", 1.2, "green"), SUN, DOME)
    return HEAD + "\n# A green sphere behind a glass pane.\n" + w + render_block([C], spp=96)


def mesh_light_visibility():
    # An emissive panel (a mesh with an emissive material) over a floor, a mirror wall on the right. The same panel
    # as a UsdLux mesh light (LightAPI on a mesh) is in the stage but inactive; check.py swaps them.
    w = world(
        CAM,
        materials(preview("grey", "(0.6,0.6,0.6)"), preview("mirror", "(0.9,0.9,0.9)", rough=0.0, metal=1.0),
                  preview("emit", "(0,0,0)", emit="(6,6,3)")),
        quad("floor", PLANE, "grey"),
        quad("mirrorwall", "[(0.5,0,-3),(5,0,-1.5),(5,4,-1.5),(0.5,4,-3)]", "mirror"),
        quad("panel", "[(-3,2.5,-1),(-1,2.5,-1),(-1,2.5,1),(-3,2.5,1)]", "emit"),
        '''    def Mesh "luxpanel" (
        active = false
        prepend apiSchemas = ["LightAPI"]
    )
    {
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-3,2.5,-1),(-1,2.5,-1),(-1,2.5,1),(-3,2.5,1)]
        uniform token subdivisionScheme = "none"
        uniform bool doubleSided = 1
        color3f inputs:color = (1, 1, 0.5)
        float inputs:intensity = 6
    }
''')
    return HEAD + "\n# Emissive panel over a floor, a mirror wall on the right; /World/luxpanel (UsdLux mesh light) is inactive.\n" + w + render_block([C], spp=128)


def visibility_prim_types():
    # Every prim type that takes its own path through the delegate, in a row over a floor, each lit by the sun from
    # the upper left so its shadow falls to the right: a mesh instanced twice (PointInstancer), curves, points, a
    # NURBS patch, a volume and an implicit sphere. All under one Xform that carries the visibility expression,
    # so check.py also tests the inheritance of the constant primvar.
    curves = ""
    pts, counts = [], []
    for i in range(10):
        x = -0.6 + 0.12 * i
        pts += [(x, 0.0, 0.0), (x, 0.7, 0.0), (x, 1.4, 0.0), (x, 2.0, 0.0)]
        counts.append(4)
    pts_s = "[" + ",".join("(%g,%g,%g)" % p for p in pts) + "]"
    curves = f'''    def BasisCurves "curves" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        uniform token type = "cubic"
        uniform token basis = "bspline"
        int[] curveVertexCounts = {counts}
        point3f[] points = {pts_s}
        float[] widths = [0.12] (interpolation = "constant")
        double3 xformOp:translate = (0.4, 0, 2.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/M/green>
    }}
'''
    points = '''    def Points "points" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        point3f[] points = [(0,0.4,0),(0.4,1.0,0.3),(-0.4,1.0,-0.3),(0,1.6,0)]
        float[] widths = [0.9] (interpolation = "constant")
        double3 xformOp:translate = (3.6, 0, 2.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/M/green>
    }
'''
    nurbs = '''    def NurbsPatch "nurbs" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        int uVertexCount = 2
        int vVertexCount = 2
        int uOrder = 2
        int vOrder = 2
        double[] uKnots = [0, 0, 1, 1]
        double[] vKnots = [0, 0, 1, 1]
        point3f[] points = [(-0.8,0,0),(0.8,0,0),(-0.8,2,0),(0.8,2,0)]
        double3 xformOp:translate = (-4.2, 0, -2.5)
        float xformOp:rotateY = 40
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateY"]
        rel material:binding = </World/M/green>
    }
'''
    volume = '''    def Volume "volume" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/M/smoke>
        rel field:density = </World/objs/volume/density>
        double3 xformOp:translate = (0.4, 1.2, -2.5)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        def OpenVDBAsset "density"
        {
            asset filePath = @./box.vdb@
            token fieldName = "density"
        }
    }
'''
    inst = '''    def PointInstancer "instances"
    {
        rel prototypes = [</World/objs/instances/proto>]
        int[] protoIndices = [0, 0]
        point3f[] positions = [(3.4, 0, -2.5), (4.8, 0, -2.5)]
        def Mesh "proto" (
            prepend apiSchemas = ["MaterialBindingAPI"]
        )
        {
            int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
            int[] faceVertexIndices = [0,1,2,3, 4,7,6,5, 0,4,5,1, 1,5,6,2, 2,6,7,3, 3,7,4,0]
            point3f[] points = [(-0.4,0,-0.4),(0.4,0,-0.4),(0.4,0,0.4),(-0.4,0,0.4),(-0.4,1.6,-0.4),(0.4,1.6,-0.4),(0.4,1.6,0.4),(-0.4,1.6,0.4)]
            uniform token subdivisionScheme = "none"
            rel material:binding = </World/M/green>
        }
    }
'''
    smoke = '''        def Material "smoke"
        {
            token outputs:volume.connect = </World/M/smoke/vol.outputs:out>
            def Shader "vol"
            {
                uniform token info:id = "kma_volume"
                color3f inputs:absorption = (3, 3, 3)
                token outputs:out
            }
        }
'''
    sph = sphere("sphere", "(0,1.0,0)", 1.0, "green").replace('translate = (0,1.0,0)', 'translate = (-4.0,1.0,2.5)')
    objs = ('    def Xform "objs"\n    {\n' +
            "".join("    " + line + "\n" if line else "\n" for chunk in (sph, curves, points, nurbs, volume, inst) for line in chunk.split("\n")[:-1]) +
            "    }\n")
    w = world(CAM,
              materials(preview("grey", "(0.6,0.6,0.6)"), preview("green", "(0.05,0.8,0.05)"), smoke),
              quad("floor", "[(-9,0,-7),(9,0,-7),(9,0,6),(-9,0,6)]", "grey"),
              objs, SIDE_SUN, DOME)
    w = w.replace("(0,4,10,1)", "(0,9,14,1)").replace("(0,0.94,-0.342,0), (0,0.342,0.94,0)", "(0,0.8412,-0.5407,0), (0,0.5407,0.8412,0)").replace("focalLength = 35", "focalLength = 40")
    return HEAD + "\n# Sphere, curves, points, NURBS patch, volume and two instances over a floor, all under /World/objs.\n" + w + render_block([C], spp=64, res=(384, 144))


SCENES = {
    "M09_shadow_catcher": shadow_catcher,
    "M09_holdout_matte": holdout_matte,
    "M09_illuminate_holdouts": illuminate_holdouts,
    "M09_shadow_catcher_lop": shadow_catcher_lop,
    "M09_background_plate": background_plate,
    "M09_ray_visibility": ray_visibility,
    "M09_ray_visibility_refract": ray_visibility_refract,
    "M09_mesh_light_visibility": mesh_light_visibility,
    "M09_visibility_prim_types": visibility_prim_types,
}


if __name__ == "__main__":
    for name, make in SCENES.items():
        if len(sys.argv) > 1 and name not in sys.argv[1:]:
            continue
        os.makedirs(os.path.join(ROOT, name), exist_ok=True)
        with open(os.path.join(ROOT, name, "scene.usda"), "w") as f:
            f.write(make())
        print("wrote", name)
