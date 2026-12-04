#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Writes the scenes tools/bench_sync.sh times: they are all sync and almost no render (64 x 64, 1 sample).

  many_meshes     N small meshes, each its own prim, with primvars and a uv map
  many_subd       N small subdivision meshes with a uv map (tangents, dicing)
  many_curves     N BasisCurves prims of linear curves (each has a point cloud of caps)
  instancer       one PointInstancer of N instances over 4 prototypes, with a primvar per instance
  moving_meshes   many_meshes with a transform that changes over an open shutter

Usage: make_sync_bench_scenes.py <out dir> [--scale 1.0]
Needs no Houdini: plain text usda.
"""
import argparse
import os
import random

HEADER = """#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    startTimeCode = 1
    endTimeCode = 1
    timeCodesPerSecond = 24
)

def Xform "World"
{
    def DomeLight "ambient"
    {
        float inputs:intensity = 0.5
    }

    def Camera "cam"
    {
        float focalLength = 50
        float horizontalAperture = 36
        float verticalAperture = 36
        float2 clippingRange = (0.1, 100000)
        double3 xformOp:translate = (0, 0, %(distance)g)
        uniform token[] xformOpOrder = ["xformOp:translate"]
%(camera)s    }
"""

FOOTER = """}

def Scope "Render"
{
    def RenderSettings "settings"
    {
        rel camera = </World/cam>
        int2 resolution = (64, 64)
        rel products = </Render/product>
        int cycles:samples = 1
%(settings)s    }

    def RenderProduct "product"
    {
        token productName = "sync_bench.exr"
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
"""

CUBE_POINTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
               (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_FACES = [0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 3, 7, 6, 2, 0, 4, 7, 3, 1, 2, 6, 5]


def tuples(values):
    return "[" + ", ".join("(" + ", ".join("%g" % c for c in v) + ")" for v in values) + "]"


def grid(count):
    side = max(1, round(count ** (1.0 / 3.0)))
    for i in range(count):
        yield (i % side - side / 2) * 2.0, (i // side % side - side / 2) * 2.0, -(i // (side * side)) * 2.0


def mesh(name, at, subdivide, moving):
    st = [(0, 0), (1, 0), (1, 1), (0, 1)] * 6
    lines = ['    def Mesh "%s"' % name, "    {",
             "        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]",
             "        int[] faceVertexIndices = %s" % CUBE_FACES,
             "        point3f[] points = %s" % tuples(CUBE_POINTS),
             '        uniform token subdivisionScheme = "%s"' % ("catmullClark" if subdivide else "none"),
             "        color3f[] primvars:displayColor = [(%g, %g, %g)]" % (random.random(), random.random(), random.random()),
             "        texCoord2f[] primvars:st = %s (" % tuples(st), '            interpolation = "faceVarying"', "        )",
             "        float[] primvars:weight = %s (" % [round(random.random(), 3) for _ in range(8)],
             '            interpolation = "vertex"', "        )",
             "        float primvars:scalar = %g (" % random.random(), '            interpolation = "constant"', "        )",
             "        color3f[] primvars:tint = %s (" % tuples([(random.random(), 0.5, 0.5) for _ in range(6)]),
             '            interpolation = "uniform"', "        )"]
    if moving:
        lines += ["        double3 xformOp:translate.timeSamples = {",
                  "            0: (%g, %g, %g)," % at, "            1: (%g, %g, %g)," % (at[0] + 0.1, at[1], at[2]),
                  "            2: (%g, %g, %g)," % (at[0] + 0.2, at[1], at[2]), "        }"]
    else:
        lines.append("        double3 xformOp:translate = (%g, %g, %g)" % at)
    lines += ['        uniform token[] xformOpOrder = ["xformOp:translate"]', "    }", ""]
    return "\n".join(lines)


def many_meshes(count, subdivide=False, moving=False):
    return "\n".join(mesh("m%d" % i, at, subdivide, moving) for i, at in enumerate(grid(count)))


def many_curves(count):
    out = []
    for i, at in enumerate(grid(count)):
        points = []
        for c in range(4):
            points += [(0.3 * c, 0.2 * k, 0.05 * k * c) for k in range(5)]
        out.append("\n".join([
            '    def BasisCurves "c%d"' % i, "    {", '        uniform token type = "linear"',
            "        int[] curveVertexCounts = [5, 5, 5, 5]", "        point3f[] points = %s" % tuples(points),
            "        float[] widths = [0.05] (", '            interpolation = "constant"', "        )",
            "        color3f[] primvars:displayColor = [(0.8, 0.5, 0.2)]",
            "        double3 xformOp:translate = (%g, %g, %g)" % at,
            '        uniform token[] xformOpOrder = ["xformOp:translate"]', "    }", ""]))
    return "\n".join(out)


def instancer(count):
    positions = list(grid(count))
    lines = ['    def PointInstancer "instancer"', "    {",
             "        point3f[] positions = %s" % tuples(positions),
             "        int[] protoIndices = %s" % [i % 4 for i in range(count)],
             "        float[] primvars:weight = %s (" % [round(random.random(), 3) for _ in range(count)],
             '            interpolation = "vertex"', "        )",
             "        color3f[] primvars:displayColor = %s (" % tuples([(i % 7 / 7.0, i % 5 / 5.0, i % 3 / 3.0) for i in range(count)]),
             '            interpolation = "vertex"', "        )",
             "        rel prototypes = [%s]" % ", ".join("</World/instancer/protos/p%d>" % p for p in range(4)),
             '        def Scope "protos"', "        {"]
    for p in range(4):
        lines += ['            def Mesh "p%d"' % p, "            {",
                  "                int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]",
                  "                int[] faceVertexIndices = %s" % CUBE_FACES,
                  "                point3f[] points = %s" % tuples([(x * (0.5 + 0.2 * p), y, z) for x, y, z in CUBE_POINTS]),
                  '                uniform token subdivisionScheme = "none"', "            }"]
    lines += ["        }", "    }", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out")
    parser.add_argument("--scale", type=float, default=1.0, help="multiplies the prim and instance counts")
    args = parser.parse_args()
    random.seed(7)
    os.makedirs(args.out, exist_ok=True)
    n = lambda count: max(1, int(count * args.scale))
    shutter = "        double shutter:open = -0.25\n        double shutter:close = 0.25\n"
    scenes = {
        "many_meshes": (many_meshes(n(20000)), "", ""),
        "many_subd": (many_meshes(n(5000), subdivide=True), "", ""),
        "many_curves": (many_curves(n(5000)), "", ""),
        "instancer": (instancer(n(300000)), "", ""),
        "moving_meshes": (many_meshes(n(10000), moving=True), shutter, ""),
    }
    for name, (body, camera, settings) in scenes.items():
        with open(os.path.join(args.out, name + ".usda"), "w") as f:
            f.write(HEADER % {"distance": 120.0, "camera": camera} + "\n" + body + FOOTER % {"settings": settings})
        print(os.path.join(args.out, name + ".usda"))


if __name__ == "__main__":
    main()
