#!/usr/bin/env python3
"""Writes the scene.usda of the M3 gap scenes (tests/scenes/M03_portal, M03_geometry_light, ...).

Each scene is a world body plus the usual render settings. check.py files are written by hand: their
expected values are Karma 22 measurements (RENDERER=BRAY_HdKarma tests/run_test.sh <scene> /opt/hfs22.0)
or analytic, as stated at the top of each file.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")

HEAD = '''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
)

# {comment}
def Xform "World"
{{
{body}
}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int karma:global:pathtracedsamples = {spp}
        int karma:global:samplesperpixel = {spp}
        int samples = {spp}
        int2 resolution = ({res}, {res})
        rel products = </Render/product>
{settings}    }}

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


def quad(name, pts, material=True, extra=""):
    p = ", ".join(f"({x}, {y}, {z})" for x, y, z in pts)
    bind = ' (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )' if material else ""
    rel = "\n        rel material:binding = </World/Materials/grey>" if material else ""
    return f'''    def Mesh "{name}"{bind}
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [{p}]
        uniform token subdivisionScheme = "none"
        uniform bool doubleSided = 1{rel}{extra}
    }}
'''


def top_camera(aperture=60, height=1.5):
    """Orthographic camera at y = height looking down -Y (up vector -Z)."""
    return f'''    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {aperture}
        float verticalAperture = {aperture}
        float focalLength = 50
        float2 clippingRange = (0.01, 1000)
        double3 xformOp:translate = (0, {height}, 0)
        float3 xformOp:rotateXYZ = (-90, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }}
'''


def front_camera(aperture=160):
    return f'''    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {aperture}
        float verticalAperture = {aperture}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 20)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
'''


def write(name, comment, body, spp=256, res=32, settings=""):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scene.usda"), "w") as f:
        f.write(HEAD.format(name=name, comment=comment, body=body, spp=spp, res=res, settings=settings))


def portal(with_portal=True):
    # A closed box of 6 x 6 x 2 whose ceiling has a 1.5 x 1.5 hole, a dome light of radiance 1 above it.
    # The camera looks down from y = 1.5: the floor is only lit through the hole, where the portal sits.
    # (Karma's portals let the dome light in only through them, Cycles' only guide the sampling, so the
    # room must have no other opening for the two to agree.)
    h = 0.75
    o = 3
    ceiling = "".join(quad(f"ceiling{i}", pts) for i, pts in enumerate([
        [(-o, 2, -o), (-o, 2, -h), (o, 2, -h), (o, 2, -o)],
        [(-o, 2, h), (-o, 2, o), (o, 2, o), (o, 2, h)],
        [(-o, 2, -h), (-o, 2, h), (-h, 2, h), (-h, 2, -h)],
        [(h, 2, -h), (h, 2, h), (o, 2, h), (o, 2, -h)]]))
    floor = quad("floor", [(-o, 0, -o), (-o, 0, o), (o, 0, o), (o, 0, -o)])
    walls = "".join(quad(f"wall{i}", pts) for i, pts in enumerate([
        [(-o, 0, -o), (o, 0, -o), (o, 2, -o), (-o, 2, -o)],
        [(-o, 0, o), (o, 0, o), (o, 2, o), (-o, 2, o)],
        [(-o, 0, -o), (-o, 0, o), (-o, 2, o), (-o, 2, -o)],
        [(o, 0, -o), (o, 0, o), (o, 2, o), (o, 2, -o)]]))
    portal_prim = '''    def PortalLight "portal"
    {
        float inputs:width = 1.5
        float inputs:height = 1.5
        double3 xformOp:translate = (0, 2, 0)
        float3 xformOp:rotateXYZ = (-90, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }
''' if with_portal else ""
    rel = "        rel portals = </World/portal>\n" if with_portal else ""
    dome = f'''    def DomeLight "light"
    {{
        float inputs:intensity = 1
{rel}    }}
'''
    return top_camera() + GREY + ceiling + floor + walls + portal_prim + dome


def plane_scene(light_body, aperture=160, extra=""):
    ground = quad("plane", [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)])
    return front_camera(aperture) + GREY + ground + light_body + extra


def mesh_light(attrs, half=0.5, z=4, facing_plane=True, name="light", extra_attr="", material=""):
    """A quad of half-size `half` at height z with LightAPI; facing -Z (towards the plane) by winding."""
    pts = [(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)]
    if facing_plane:
        pts = pts[::-1] if False else [pts[0], pts[3], pts[2], pts[1]]   # normal -Z
    p = ", ".join(f"({x}, {y}, {zz})" for x, y, zz in pts)
    a = "\n".join(f"        {l}" for l in attrs)
    return f'''    def Mesh "{name}" (
        prepend apiSchemas = ["LightAPI"{material}]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [{p}]
        uniform token subdivisionScheme = "none"
        uniform bool doubleSided = 0
{a}
    }}
'''


def sky_scene(altitude=45, azimuth=0, turbidity=3, albedo=0.5, yaw=0, pitch=0, extra="", fov_aperture=36, ground_color=(0, 0, 0)):
    """A KarmaSkyDomeLight seen directly (renderlightgeo) by a perspective camera of 90 degrees."""
    cam = f'''    def Camera "cam"
    {{
        float horizontalAperture = {fov_aperture}
        float verticalAperture = {fov_aperture}
        float focalLength = 18
        float3 xformOp:rotateXYZ = ({pitch}, {yaw}, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}
'''
    sky = f'''    def KarmaSkyDomeLight "sky"
    {{
        float inputs:solar_altitude = {altitude}
        float inputs:solar_azimuth = {azimuth}
        float inputs:turbidity = {turbidity}
        color3f inputs:ground_albedo = ({albedo}, {albedo}, {albedo})
        color3f inputs:ground_color = {tuple(ground_color)}
        bool inputs:karma:light:renderlightgeo = 1
{extra}    }}
'''
    return cam + sky


def floor_sky():
    # the sky lighting an up-facing floor, seen from above
    floor = quad("floor", [(-9, 0, -9), (-9, 0, 9), (9, 0, 9), (9, 0, -9)])
    sky = '''    def KarmaSkyDomeLight "sky"
    {
        float inputs:solar_altitude = 20
        float inputs:turbidity = 3
        color3f inputs:ground_color = (0, 0, 0)
    }
'''
    return top_camera(aperture=60, height=3) + GREY + floor + sky


def rect_flip(token):
    return plane_scene('''    def RectLight "light"
    {
        float inputs:intensity = 100
        float inputs:width = 6
        float inputs:height = 6
        asset inputs:texture:file = @quads.exr@
        token inputs:karma:light:recttextureflip = "%s"
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
''' % token)


def rect_at_4(attrs, rotate=False, intensity=100):
    a = "\n".join("        " + x for x in attrs)
    rot = "        float3 xformOp:rotateXYZ = (0, 180, 0)\n" if rotate else ""
    order = '["xformOp:translate", "xformOp:rotateXYZ"]' if rotate else '["xformOp:translate"]'
    return plane_scene(f'''    def RectLight "light"
    {{
        float inputs:intensity = {intensity}
        float inputs:width = 1
        float inputs:height = 1
{a}
        double3 xformOp:translate = (0, 0, 4)
{rot}        uniform token[] xformOpOrder = {order}
    }}
''')


def sphere_at_4(attrs):
    a = "\n".join("        " + x for x in attrs)
    return plane_scene(f'''    def SphereLight "light"
    {{
        float inputs:intensity = 100
        float inputs:radius = 0.5
{a}
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
''')


def gel_filter(attrs):
    a = "\n".join("        " + x for x in attrs)
    return plane_scene(f'''    def RectLight "light"
    {{
        float inputs:intensity = 100
        float inputs:width = 2
        float inputs:height = 2
        rel light:filters = </World/filter>
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
    def LightFilter "filter"
    {{
        uniform token lightFilter:shaderId = "kma_lfilter_gel"
        uniform token kma:lightFilter:shaderId = "kma_lfilter_gel"
{a}
    }}
''')


def shadow_scene(attrs):
    """A sphere light at (6, 0, 6) and a 1 x 2 occluder at z = 2 whose shadow falls on the plane around x = -2 (the camera sees
    x in -8..8, the occluder itself at x in 0..1)."""
    a = "\n".join("        " + x for x in attrs)
    occ = quad("occluder", [(0.0, -1.0, 2.0), (1.0, -1.0, 2.0), (1.0, 1.0, 2.0), (0.0, 1.0, 2.0)])
    light = f'''    def SphereLight "light" (
        prepend apiSchemas = ["ShadowAPI"]
    )
    {{
        float inputs:intensity = 100
        float inputs:radius = 0.25
{a}
        double3 xformOp:translate = (6, 0, 6)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
'''
    return plane_scene(light, extra=occ)


def cone_scene(softness):
    return plane_scene(f'''    def SphereLight "light" (
        prepend apiSchemas = ["ShapingAPI"]
    )
    {{
        float inputs:intensity = 500
        float inputs:radius = 0.1
        float inputs:shaping:cone:angle = 30
        float inputs:shaping:cone:softness = {softness}
        double3 xformOp:translate = (0, 0, 4)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
''')


def light_with_material():
    # A big mesh light at z = 1 between the camera and a plane, intensity 0.5, bound to the 0.5 grey material, under a dome light of 1:
    # its pixels are the material lit by the dome plus the light's own emission.
    bind = "\n        rel material:binding = </World/Materials/grey>"
    light = mesh_light(["float inputs:intensity = 0.5"], half=5, z=1, facing_plane=False, material=', "MaterialBindingAPI"').replace(
        "uniform bool doubleSided = 0", "uniform bool doubleSided = 0" + bind)
    dome = '''    def DomeLight "dome"
    {
        float inputs:intensity = 1
    }
'''
    return front_camera() + GREY + quad("plane", [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)]) + light + dome


def sky_wall(altitude, turbidity, albedo):
    """A grey wall facing +Z (a vertical surface sees the sky near the horizon most), lit by a KarmaSkyDomeLight with a black ground."""
    wall = quad("wall", [(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)])
    sky = f'''    def KarmaSkyDomeLight "sky"
    {{
        float inputs:solar_altitude = {altitude}
        float inputs:solar_azimuth = 90
        float inputs:turbidity = {turbidity}
        color3f inputs:ground_albedo = ({albedo}, {albedo}, {albedo})
        color3f inputs:ground_color = (0, 0, 0)
    }}
'''
    return front_camera(120) + GREY + wall + sky


def tube_shadow(attrs):
    a = "\n".join("        " + x for x in attrs)
    return plane_scene(f'''    def SphereLight "top"
    {{
        float inputs:intensity = 400
        float inputs:radius = 0.2
        double3 xformOp:translate = (0, 0, 8)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
    def CylinderLight "tube"
    {{
        float inputs:intensity = 0.001
        float inputs:radius = 0.8
        float inputs:length = 6
{a}
        double3 xformOp:translate = (0, 0, 3)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}
''')


SCENES = {
    "M03_geometry_light": ("A 1 x 1 mesh with LightAPI (intensity 100) 4 units above the grey plane, facing it: a mesh light.",
                           lambda: plane_scene(mesh_light(["float inputs:intensity = 100", 'uniform token light:materialSyncMode = "noMaterialResponse"']))),
    "M03_geometry_light_normalize": ("A 2 x 2 mesh light, intensity 100 with normalize and exposure +1 and a warm tint: radiance = intensity * 2 / area.",
                           lambda: plane_scene(mesh_light(["float inputs:intensity = 100", "bool inputs:normalize = 1", "float inputs:exposure = 1",
                                                           "color3f inputs:color = (1, 0.5, 0.25)"], half=1))),
    "M03_physical_sky": ("KarmaSkyDomeLight seen by a 90 degree camera at the horizon: sun 20 degrees up towards -Z, turbidity 6, ground albedo 0.1, ground colour (0.2, 0.1, 0.05).",
                         lambda: sky_scene(altitude=20, azimuth=0, turbidity=6, albedo=0.1, ground_color=(0.2, 0.1, 0.05))),
    "M03_physical_sky_rotated": ("KarmaSkyDomeLight with the sun 60 degrees up at azimuth 135, turbidity 2, albedo 0.3, exposure -1, tint (1, 0.8, 0.6), no horizon blur; camera yawed 200 degrees.",
                         lambda: sky_scene(altitude=60, azimuth=135, turbidity=2, albedo=0.3, yaw=200, ground_color=(0.05, 0.1, 0.2),
                                           extra="        float inputs:exposure = -1\n        color3f inputs:color = (1, 0.8, 0.6)\n        float inputs:horizon_blur = 0\n")),
    "M03_physical_sky_light": ("A grey wall lit by a KarmaSkyDomeLight (sun 50 degrees up at azimuth 90, ground colour (0.3, 0.2, 0.1)): the sky and the ground colour light the scene.",
                         lambda: plane_scene("", extra='''    def KarmaSkyDomeLight "sky"
    {
        float inputs:solar_altitude = 50
        float inputs:solar_azimuth = 90
        color3f inputs:ground_color = (0.3, 0.2, 0.1)
    }
''')),
    "M03_physical_sky_floor": ("A grey floor seen from above, lit by the sky only (KarmaSkyDomeLight, sun 20 degrees up, turbidity 3, black ground).",
                         lambda: floor_sky()),
    "M03_rect_flip_none": ("Rect light texture quads.exr (red top left, green top right, blue bottom left, yellow bottom right) with Karma's Flip Rectangle Light Texture = None.",
                           lambda: rect_flip("None")),
    "M03_rect_flip_x": ("Same with Flip X (Karma's default).", lambda: rect_flip("Flip X")),
    "M03_rect_flip_y": ("Same with Flip Y.", lambda: rect_flip("Flip Y")),
    "M03_rect_flip_xy": ("Same with Flip XY.", lambda: rect_flip("Flip XY")),
    "M03_single_sided": ("1 x 1 rect light turned away from the plane with Single Sided off (inputs:karma:light:singlesided = 0): it lights the plane like a light facing it.",
                         lambda: rect_at_4(["bool inputs:karma:light:singlesided = 0"], rotate=True)),
    "M03_single_sided_default": ("The same rect light turned away from the plane with the default (single sided): the plane stays dark.",
                                 lambda: rect_at_4([], rotate=True)),
    "M03_spread": ("1 x 1 rect light, intensity 10, Karma spread 0.5: a narrow lobe around its axis.",
                   lambda: rect_at_4(["float inputs:karma:light:spread = 0.5"], intensity=10)),
    "M03_contribs_off": ("Sphere light whose Contributions is 'reflect': it does not light the diffuse plane.",
                         lambda: sphere_at_4(['string inputs:karma:light:contribs = "reflect"'])),
    "M03_contribs_on": ("Sphere light whose Contributions is 'diffuse': it lights the diffuse plane like M03_sphere.",
                        lambda: sphere_at_4(['string inputs:karma:light:contribs = "diffuse"'])),
    "M03_diffuse_off": ("Sphere light with UsdLux inputs:diffuse = 0: it does not light the diffuse plane.",
                        lambda: sphere_at_4(["float inputs:diffuse = 0"])),
    "M03_light_filter_gel": ("2 x 2 rect light with a Karma gel light filter: tint (1, 0.5, 0.25), intensity 2, exposure +1 (the colour is scaled by 4, 2 and 1).",
                             lambda: gel_filter(["color3f inputs:tint = (1, 0.5, 0.25)", "float inputs:intensity = 2", "float inputs:exposure = 1"])),
    "M03_light_filter_gel_off": ("The same with the filter's diffuse multiplier 0: the diffuse plane gets no light.",
                                 lambda: gel_filter(["float inputs:diffuse = 0"])),
    "M03_shadow_color": ("Sphere light with shadow:color (1, 0.5, 0.25) casting the shadow of a small occluder on the plane: the shadow is lit by that share of the light.",
                         lambda: shadow_scene(["color3f inputs:shadow:color = (1, 0.5, 0.25)"])),
    "M03_cone_softness_75": ("Sphere light, cone 30 degrees, softness 0.75 (Karma-measured profile).", lambda: cone_scene(0.75)),
    "M03_cone_softness_100": ("Sphere light, cone 30 degrees, softness 1: the whole cone fades.", lambda: cone_scene(1.0)),
    "M03_single_sided_cycles": ("The same with the Cycles name of the property, inputs:cycles:light:single_sided = 0.",
                                lambda: rect_at_4(["bool inputs:cycles:light:single_sided = 0"], rotate=True)),
    "M03_use_diffuse_cycles": ("Sphere light with inputs:cycles:light:use_diffuse = 0: it does not light the diffuse plane.",
                               lambda: sphere_at_4(["bool inputs:cycles:light:use_diffuse = 0"])),
    "M03_geometry_light_material": ("A mesh light (intensity 0.5) bound to the 0.5 grey material under a dome light of 1: the material keeps its look and the light's emission is added.",
                                    lambda: light_with_material()),
    "M03_physical_sky_wall": ("A vertical grey wall lit by the sky alone (sun 50 degrees up at azimuth 90, black ground): Karma and Cycles agree.",
                              lambda: sky_wall(50, 3, 0.5)),
    "M03_physical_sky_wall_low": ("The same with the sun 15 degrees up, turbidity 6 and ground albedo 0.1: the wall sees the bright horizon.",
                                  lambda: sky_wall(15, 6, 0.1)),
    "M03_lightgeo_shadow": ("A sphere light above a nearly dark cylinder light (radius 0.8, length 6) whose geometry casts shadows (inputs:karma:light:lightgeocastsshadow).",
                            lambda: tube_shadow(["bool inputs:karma:light:lightgeocastsshadow = 1"])),
    "M03_lightgeo_noshadow": ("The same with the default: the cylinder light's geometry casts no shadow.",
                              lambda: tube_shadow([])),
    "M03_portal": ("Dome light (radiance 1) seen through a 1.5 x 1.5 hole of a ceiling; a PortalLight sits in the hole. "
                   "Portals only guide sampling, so the image equals the one without portal.",
                   lambda: portal(True)),
}

if __name__ == "__main__":
    for name in (sys.argv[1:] or SCENES):
        comment, build = SCENES[name]
        write(name, comment, build())
