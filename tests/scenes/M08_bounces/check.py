# hython check: bounce limits in a furnace (see scene.usda): the camera sees the emissive wall of a closed
# sphere, E = 1, diffuse albedo 0.5. Cycles treats the emissive wall as a light, so a limit of N
# diffuse bounces gives 1 + 0.5 + ... + 0.5^(N+1) = 2 - 0.5^(N+1) (analytic, matches the render).
# Karma measured on this scene (Houdini 21): diffuselimit 0, 1, 2, 4 -> 1.0, 1.5, 1.749, 1.933, i.e. one
# step behind, because Karma counts the light from emissive geometry as an indirect bounce; the plain
# Karma `karma:object:diffuselimit` name is still mapped one to one (the scene itself uses it).
# The same furnace with a metal wall gives the same curve for the glossy limit, and three stacked 50 %
# transparent planes need `cycles:max_transparent_bounces` >= 2 to be seen (0.5^3 = 0.125 of the wall).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import variant

here = os.path.dirname(os.path.abspath(__file__))


def avg(img):
    return sum(img.getpixel(x, y)[0] for x in range(16) for y in range(16)) / 256


def close(got, want, tol, what):
    assert abs(got - want) <= tol, f"{what}: got {got:.4f}, expected {want:.4f}"


close(avg(oiio.ImageBuf(sys.argv[1])), 1.75, 0.03, "karma:object:diffuselimit = 1")
for n in (0, 2, 5):
    img = variant.render(here, f"int cycles:max_diffuse_bounces = {n}", f"diffuse{n}")[0]
    close(avg(img), 2 - 0.5 ** (n + 1), 0.03, f"max_diffuse_bounces {n}")

# a cycles: name wins over Karma's "indirect limit linked to the colour limit": the bounces are clamped
# to the 0.1 asked for, not to the colour limit of 10, which would change nothing
clamp = "float cycles:clamp_indirect = 0.1\nfloat karma:global:colorlimit = 10\n"
plain = avg(variant.render(here, clamp, "clamp_plain")[0])
linked = avg(variant.render(here, clamp + "bool karma:global:colorlimitindlinked = 1", "clamp_linked")[0])
close(linked, plain, 0.03, "cycles:clamp_indirect with a linked Karma limit")
assert plain < 1.72, f"clamp_indirect must be visible here: {plain} (1.75 without it)"

# the total limit caps diffuse bounces too
img = variant.render(here, "int cycles:max_bounces = 1\nint cycles:max_diffuse_bounces = 16", "total1")[0]
close(avg(img), 1.75, 0.03, "max_bounces 1")

metal = """over "World"
{
    over "Materials"
    {
        over "wall"
        {
            over "surf"
            {
                color3f inputs:diffuseColor = (0.5, 0.5, 0.5)
                float inputs:metallic = 1
                float inputs:roughness = 0.3
            }
        }
    }
}"""
levels = []
for n in (0, 1, 8):
    img = variant.render(here, f"int cycles:max_glossy_bounces = {n}\nint cycles:max_diffuse_bounces = 0", f"glossy{n}", prims=metal)[0]
    levels.append(avg(img))
close(levels[0], 1.5, 0.05, "max_glossy_bounces 0")
close(levels[2], 2.0, 0.05, "max_glossy_bounces 8")
assert levels[0] < levels[1] < levels[2], levels

layers = "".join(f"""    def Mesh "layer{i}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-9, -9, {z}), (9, -9, {z}), (9, 9, {z}), (-9, 9, {z})]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/glass>
    }}
""" for i, z in enumerate((-2, -3, -4)))
glass = f"""over "World"
{{
{layers}    over "Materials"
    {{
        def Material "glass"
        {{
            token outputs:surface.connect = </World/Materials/glass/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0, 0, 0)
                float inputs:opacity = 0.5
                float inputs:ior = 1
                token outputs:surface
            }}
        }}
    }}
}}"""
for n, want, tol in ((1, 0.0, 0.01), (2, 0.125, 0.01), (8, 0.158, 0.03)):
    img = variant.render(here, f"int cycles:max_transparent_bounces = {n}", f"transparent{n}", prims=glass)[0]
    close(avg(img), want, tol, f"max_transparent_bounces {n}")
print("M08_bounces OK")
