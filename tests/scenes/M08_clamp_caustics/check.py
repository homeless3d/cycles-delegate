# hython check: sample clamping and caustics.
# Clamp (Karma measured, Houdini 21, same scene): `karma:global:colorlimit` = 1 clamps the bright centre
# of the plane to exactly 1.0 (Karma 1.0, 1.0, 1.0 at pixels x = 16, 20, 24 of row 16; Cycles 1.00, 1.00,
# 0.98), and limits of 5 and 100 change nothing (centre 3.08 in Cycles, 3.07 in Karma). The clamp is
# `cycles:clamp_direct` (direct light) and `cycles:clamp_indirect`; Karma's colorlimit maps to the direct
# one, colorlimitindirect to the indirect one.
# Caustics (analytic/relative, Karma has only a per-object switch): with a mirror ball next to the plane, light
# reflected by the ball adds energy near it (diffuse -> mirror -> light); switching reflective caustics
# off removes it, and the Karma name `karma:object:causticsenable = 0` gives the identical image.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import variant

here = os.path.dirname(os.path.abspath(__file__))


def row(img):
    return [img.getpixel(x, 16)[0] for x in (16, 20, 24, 28)]


plain = row(oiio.ImageBuf(sys.argv[1]))
assert abs(plain[0] - 3.07) < 0.25 and abs(plain[3] - 0.49) < 0.05, plain  # unclamped, as without a limit

for tag, lines in (("karma", "float karma:global:colorlimit = 1\nfloat karma:global:colorlimitindirect = 1"),
                   ("cycles", "float cycles:clamp_direct = 1")):
    got = row(variant.render(here, lines, "clamp_" + tag)[0])
    assert all(abs(g - 1.0) < 0.05 for g in got[:3]), (tag, got)
    assert abs(got[3] - plain[3]) < 0.03, (tag, got)  # below the clamp nothing changes
got = row(variant.render(here, "float karma:global:colorlimit = 100", "clamp_high")[0])
assert all(abs(g - p) < 0.05 for g, p in zip(got, plain)), got

ball = """over "World"
{
    def Sphere "ball" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        double radius = 1
        double3 xformOp:translate = (-5, 0, 1)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        rel material:binding = </World/Materials/mirror>
    }
    over "Materials"
    {
        def Material "mirror"
        {
            token outputs:surface.connect = </World/Materials/mirror/surf.outputs:surface>
            def Shader "surf"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (1, 1, 1)
                float inputs:metallic = 1
                float inputs:roughness = 0.0
                token outputs:surface
            }
        }
    }
}"""


def plane_mean(img):
    total = n = 0
    for x in range(0, 14):
        for y in range(6, 27):
            wx, wy = (x + 0.5 - 16) / 2, (16 - y - 0.5) / 2
            if (wx + 5) ** 2 + wy ** 2 < 1.5 ** 2:
                continue  # the ball itself
            total += img.getpixel(x, y)[0]
            n += 1
    return total / n


base = "int cycles:samples = 256\nfloat cycles:clamp_indirect = 0\n"
on = plane_mean(variant.render(here, base + "bool cycles:caustics_reflective = 1", "caustics_on", prims=ball)[0])
off = plane_mean(variant.render(here, base + "bool cycles:caustics_reflective = 0", "caustics_off", prims=ball)[0])
karma_off = plane_mean(variant.render(here, base + "bool karma:object:causticsenable = 0", "caustics_karma", prims=ball)[0])
assert on > off * 1.004, (on, off)
assert abs(karma_off - off) < 1e-6, (karma_off, off)
print("M08_clamp_caustics OK")
