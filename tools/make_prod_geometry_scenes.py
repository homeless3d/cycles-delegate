#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Writes the synthetic production-scale geometry scenes of the QA campaign: no third-party data,
everything generated with numpy and written as crate files (.usdc) next to a small .usda with the camera, lights and render settings.

  polys5m        500 meshes of 10 000 quads (5 M quads, 10 M triangles), vertex normals, a uv map
  polys20m       200 meshes of 100 000 quads (20 M quads)
  polys50m       one giant mesh of 25 M quads plus 250 meshes of 100 000 quads (50 M quads)
  instances1m    one PointInstancer of 1 000 000 instances of 20 prototypes (rocks of 320 to 2 000 faces), per-instance colour
  deep           20 000 cubes at the leaves of a 12 level hierarchy of transforms
  materials2k    2 000 meshes, each with its own UsdPreviewSurface material
  subd_cage      a Catmull-Clark cage of 250 000 quads with creases, corners and holes, and the same triangulated
  primvars       a 2 M quad mesh with constant, uniform, vertex and face-varying primvars of 1, 2, 3 and 4 floats
  nested         nested PointInstancers: 400 trees of 500 leaves (200 000 leaves), leaf colour per instance

Usage: make_prod_geometry_scenes.py <out dir> [scene ...] [--scale 1.0]
Needs the pxr module (Houdini's python: LD_LIBRARY_PATH=$HFS/dsolib PYTHONPATH=$HFS/houdini/python3.11libs $HFS/python/bin/python3.11).
"""
import argparse
import os

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

SETTINGS = """#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Y"
    renderSettingsPrimPath = "/Render/settings"
    subLayers = [@%(geo)s@]
)

def Xform "World"
{
    def DomeLight "sky"
    {
        float inputs:intensity = 0.4
    }

    def DistantLight "sun"
    {
        float inputs:intensity = 2
        float inputs:angle = 2
        float3 xformOp:rotateXYZ = (-50, 30, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }

    def Camera "cam"
    {
        float focalLength = 35
        float horizontalAperture = 36
        float verticalAperture = 20.25
        float2 clippingRange = (0.1, 100000)
        matrix4d xformOp:transform = %(camera)s
        uniform token[] xformOpOrder = ["xformOp:transform"]
    }
}

def Scope "Render"
{
    def RenderSettings "settings"
    {
        rel camera = </World/cam>
        int2 resolution = (960, 540)
        rel products = </Render/product>
        int cycles:samples = 16
        int karma:global:pathtracedsamples = 16
    }

    def RenderProduct "product"
    {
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


def look_at(eye, target):
    """A camera matrix (row vectors, USD's convention) at `eye` looking at `target`, Y up."""
    m = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(0, 1, 0)).GetInverse()
    return "(" + ", ".join("(" + ", ".join("%.9g" % m[r][c] for c in range(4)) + ")" for r in range(4)) + ")"


def grid_mesh(n, size=1.0, wave=0.05, seed=0):
    """An n x n quad grid in XZ, size wide, with a few waves in Y: points, counts, indices, vertex normals, st."""
    u = np.linspace(-0.5, 0.5, n + 1, dtype=np.float64) * size
    x, z = np.meshgrid(u, u, indexing="xy")
    k = 2 * np.pi * (3 + seed % 5) / size
    y = wave * size * (np.sin(k * x) * np.cos(k * z * 0.7))
    points = np.stack([x, y, z], axis=-1).reshape(-1, 3).astype(np.float32)
    dydx = wave * size * k * np.cos(k * x) * np.cos(k * z * 0.7)
    dydz = -wave * size * k * 0.7 * np.sin(k * x) * np.sin(k * z * 0.7)
    normals = np.stack([-dydx, np.ones_like(x), -dydz], axis=-1).reshape(-1, 3)
    normals = (normals / np.linalg.norm(normals, axis=1, keepdims=True)).astype(np.float32)
    i = np.arange(n)[None, :] + (n + 1) * np.arange(n)[:, None]
    # wound so that the normal is +Y (right handed: counter-clockwise seen from above)
    quads = np.stack([i, i + n + 1, i + n + 2, i + 1], axis=-1).reshape(-1).astype(np.int32)
    counts = np.full(n * n, 4, dtype=np.int32)
    st = np.stack([(x / size + 0.5), (z / size + 0.5)], axis=-1).reshape(-1, 2).astype(np.float32)
    return points, counts, quads, normals, st


def add_mesh(stage, path, points, counts, indices, normals=None, st=None, scheme="none", translate=None, color=None):
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(indices))
    mesh.CreateSubdivisionSchemeAttr(scheme)
    lo, hi = points.min(axis=0), points.max(axis=0)
    mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, lo)), Gf.Vec3f(*map(float, hi))]))
    if normals is not None:
        mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(normals))
        mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    api = UsdGeom.PrimvarsAPI(mesh)
    if st is not None:
        api.CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex).Set(Vt.Vec2fArray.FromNumpy(st))
    if color is not None:
        api.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.constant).Set(
            Vt.Vec3fArray([Gf.Vec3f(*color)]))
    if translate is not None:
        mesh.AddTranslateOp().Set(Gf.Vec3d(*translate))
    return mesh


def new_stage(path):
    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
    return stage


def field(stage, count, quads_each, spacing, prefix="/World/geo/m"):
    """count meshes of quads_each quads laid out on a square grid in XZ; returns the half width of the field."""
    n = int(round(np.sqrt(quads_each)))
    side = int(np.ceil(np.sqrt(count)))
    rng = np.random.default_rng(1)
    for m in range(count):
        points, counts, indices, normals, st = grid_mesh(n, size=spacing * 0.9, seed=m)
        at = ((m % side - side / 2 + 0.5) * spacing, 0.0, (m // side - side / 2 + 0.5) * spacing)
        add_mesh(stage, "%s%d" % (prefix, m), points, counts, indices, normals, st, translate=at,
                 color=tuple(float(c) for c in rng.uniform(0.2, 0.9, 3)))
    return side * spacing / 2


def write(out, name, geo_stage_fn, camera):
    geo = os.path.join(out, name + "_geo.usdc")
    stage = new_stage(geo)
    geo_stage_fn(stage)
    stage.GetRootLayer().Save()
    with open(os.path.join(out, name + ".usda"), "w") as f:
        f.write(SETTINGS % {"geo": os.path.basename(geo), "camera": camera})
    print(os.path.join(out, name + ".usda"))


def polys(count, quads_each, giant=0):
    def build(stage):
        half = field(stage, count, quads_each, 10.0)
        if giant:
            n = int(round(np.sqrt(giant)))
            points, counts, indices, normals, st = grid_mesh(n, size=2 * half, wave=0.01)
            add_mesh(stage, "/World/geo/giant", points, counts, indices, normals, st, translate=(0, -1.0, 0),
                     color=(0.5, 0.5, 0.45))
    return build


def rock(seed, subdiv):
    """A lumpy sphere of 6 * subdiv^2 quads (a cube projected on a sphere and displaced)."""
    rng = np.random.default_rng(seed)
    faces, pts, index = [], [], {}
    n = subdiv
    for axis in range(3):
        for sign in (-1, 1):
            base = len(pts)
            for j in range(n + 1):
                for i in range(n + 1):
                    a, b = -1 + 2 * i / n, -1 + 2 * j / n
                    p = [0.0, 0.0, 0.0]
                    p[axis] = sign
                    p[(axis + 1) % 3] = a
                    p[(axis + 2) % 3] = b
                    pts.append(p)
            for j in range(n):
                for i in range(n):
                    q = [base + j * (n + 1) + i, base + j * (n + 1) + i + 1, base + (j + 1) * (n + 1) + i + 1,
                         base + (j + 1) * (n + 1) + i]
                    faces.append(q if sign > 0 else q[::-1])
    pts = np.array(pts, dtype=np.float64)
    # weld the shared edges of the cube's faces
    key = np.round(pts * 1e5).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1)
    pts = pts[first]
    faces = inverse[np.array(faces)]
    d = pts / np.linalg.norm(pts, axis=1, keepdims=True)
    freq = rng.uniform(1.5, 3.5, 3)
    r = 1 + 0.15 * np.sin(freq[0] * d[:, 0] + seed) * np.sin(freq[1] * d[:, 1]) * np.cos(freq[2] * d[:, 2])
    pts = (d * r[:, None] * rng.uniform(0.6, 1.4, 3)).astype(np.float32)
    # the winding of the cube faces above is outward for sign > 0 on axis 0 only; fix each face against its centre
    v = pts[faces]
    nrm = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    outward = (nrm * v.mean(axis=1)).sum(axis=1) > 0
    faces[~outward] = faces[~outward][:, ::-1]
    return pts, np.full(len(faces), 4, dtype=np.int32), faces.reshape(-1).astype(np.int32)


def instances(count, prototypes=20):
    def build(stage):
        inst = UsdGeom.PointInstancer.Define(stage, "/World/scatter")
        protos = []
        for p in range(prototypes):
            pts, counts, idx = rock(p, 4 + (p % 5) * 3)
            path = "/World/scatter/protos/rock%d" % p
            add_mesh(stage, path, pts, counts, idx, color=(0.5, 0.45, 0.4))
            protos.append(path)
        UsdGeom.Scope.Define(stage, "/World/scatter/protos")
        inst.CreatePrototypesRel().SetTargets([Sdf.Path(p) for p in protos])
        rng = np.random.default_rng(3)
        side = 400.0 * np.sqrt(count / 1e6)
        pos = np.stack([rng.uniform(-side, side, count), np.zeros(count), rng.uniform(-side, side, count)], axis=1)
        inst.CreatePositionsAttr(Vt.Vec3fArray.FromNumpy(pos.astype(np.float32)))
        inst.CreateProtoIndicesAttr(Vt.IntArray.FromNumpy((np.arange(count) % prototypes).astype(np.int32)))
        angle = rng.uniform(0, np.pi, count)
        quats = np.stack([np.cos(angle), np.zeros(count), np.sin(angle), np.zeros(count)], axis=1).astype(np.float16)
        inst.CreateOrientationsAttr(Vt.QuathArray.FromNumpy(quats))
        inst.CreateScalesAttr(Vt.Vec3fArray.FromNumpy(np.repeat(rng.uniform(0.3, 1.2, (count, 1)), 3, axis=1).astype(np.float32)))
        UsdGeom.PrimvarsAPI(inst).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
            Vt.Vec3fArray.FromNumpy(rng.uniform(0.2, 0.9, (count, 3)).astype(np.float32)))
        add_mesh(stage, "/World/ground", *grid_mesh(4, size=4 * side, wave=0)[:3], translate=(0, -0.5, 0), color=(0.3, 0.3, 0.3))
    return build


def deep(leaves, depth=12):
    def build(stage):
        pts, counts, idx = rock(0, 1)
        per_level = int(np.ceil(leaves ** (1.0 / depth)))
        rng = np.random.default_rng(5)
        made = [0]

        def branch(path, level):
            for k in range(per_level):
                if made[0] >= leaves:
                    return
                child = "%s/x%d" % (path, k)
                if level == depth:
                    add_mesh(stage, child, pts, counts, idx, color=tuple(float(c) for c in rng.uniform(0.2, 0.9, 3)),
                             translate=tuple(float(c) for c in rng.uniform(-1.5, 1.5, 3)))
                    made[0] += 1
                else:
                    x = UsdGeom.Xform.Define(stage, child)
                    x.AddTranslateOp().Set(Gf.Vec3d(*rng.uniform(-6, 6, 3) * 0.6 ** (level / 2)))
                    x.AddRotateYOp().Set(float(rng.uniform(0, 360)))
                    branch(child, level + 1)
        UsdGeom.Xform.Define(stage, "/World/geo")
        branch("/World/geo", 1)
    return build


def materials(count):
    def build(stage):
        UsdGeom.Scope.Define(stage, "/World/mtl")
        side = int(np.ceil(np.sqrt(count)))
        rng = np.random.default_rng(9)
        pts, counts, idx = rock(1, 6)
        for m in range(count):
            mat = UsdShade.Material.Define(stage, "/World/mtl/m%d" % m)
            sh = UsdShade.Shader.Define(stage, "/World/mtl/m%d/surf" % m)
            sh.CreateIdAttr("UsdPreviewSurface")
            sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*map(float, rng.uniform(0.1, 0.9, 3))))
            sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(rng.uniform(0.2, 0.8)))
            sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(float(m % 3 == 0))
            mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
            at = ((m % side - side / 2) * 3.0, 0.0, (m // side - side / 2) * 3.0)
            mesh = add_mesh(stage, "/World/geo/r%d" % m, pts, counts, idx, translate=at)
            UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
    return build


def subd_cage(quads):
    def build(stage):
        n = int(round(np.sqrt(quads)))
        points, counts, indices, normals, st = grid_mesh(n, size=40.0, wave=0.08)
        # a coarse cage: exaggerate the waves so the limit surface differs from the cage
        mesh = add_mesh(stage, "/World/geo/cage", points, counts, indices, st=st, scheme="catmullClark", translate=(-21, 0, 0),
                        color=(0.6, 0.6, 0.65))
        rng = np.random.default_rng(11)
        rows = rng.choice(n, 40, replace=False)
        crease_idx, crease_len = [], []
        for r in rows:  # creases along 40 rows of edges
            line = [int(v) for v in r * (n + 1) + np.arange(n + 1)]
            crease_idx += line
            crease_len.append(len(line))
        mesh.CreateCreaseIndicesAttr(Vt.IntArray(crease_idx))
        mesh.CreateCreaseLengthsAttr(Vt.IntArray(crease_len))
        mesh.CreateCreaseSharpnessesAttr(Vt.FloatArray([float(s) for s in rng.uniform(1, 10, len(crease_len))]))
        mesh.CreateCornerIndicesAttr(Vt.IntArray([int(c) for c in rng.choice(len(points), 200, replace=False)]))
        mesh.CreateCornerSharpnessesAttr(Vt.FloatArray([10.0] * 200))
        mesh.CreateHoleIndicesAttr(Vt.IntArray(sorted(int(h) for h in rng.choice(n * n, 2000, replace=False))))
        # the same surface triangulated: each quad split in two
        q = indices.reshape(-1, 4)
        tris = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]], axis=1).reshape(-1).astype(np.int32)
        add_mesh(stage, "/World/geo/cage_tri", points, np.full(2 * n * n, 3, dtype=np.int32), tris, st=st,
                 scheme="catmullClark", translate=(21, 0, 0), color=(0.65, 0.6, 0.6))
    return build


def primvars(quads):
    def build(stage):
        n = int(round(np.sqrt(quads)))
        points, counts, indices, normals, st = grid_mesh(n, size=40.0)
        mesh = add_mesh(stage, "/World/geo/pv", points, counts, indices, normals, st)
        api = UsdGeom.PrimvarsAPI(mesh)
        rng = np.random.default_rng(2)
        nf, nv, nc = len(counts), len(points), len(indices)
        api.CreatePrimvar("c1", Sdf.ValueTypeNames.Float, UsdGeom.Tokens.constant).Set(0.5)
        api.CreatePrimvar("u3", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.uniform).Set(
            Vt.Vec3fArray.FromNumpy(rng.uniform(0, 1, (nf, 3)).astype(np.float32)))
        api.CreatePrimvar("v1", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.vertex).Set(
            Vt.FloatArray.FromNumpy(rng.uniform(0, 1, nv).astype(np.float32)))
        api.CreatePrimvar("f4", Sdf.ValueTypeNames.Float4Array, UsdGeom.Tokens.faceVarying).Set(
            Vt.Vec4fArray.FromNumpy(rng.uniform(0, 1, (nc, 4)).astype(np.float32)))
        api.CreatePrimvar("uv2", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying).Set(
            Vt.Vec2fArray.FromNumpy(rng.uniform(0, 1, (nc, 2)).astype(np.float32)))
        api.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
            Vt.Vec3fArray.FromNumpy(rng.uniform(0.2, 0.9, (nv, 3)).astype(np.float32)))
    return build


def nested(trees, leaves):
    def build(stage):
        forest = UsdGeom.PointInstancer.Define(stage, "/World/forest")
        UsdGeom.Scope.Define(stage, "/World/forest/protos")
        tree = UsdGeom.PointInstancer.Define(stage, "/World/forest/protos/tree")
        UsdGeom.Scope.Define(stage, "/World/forest/protos/tree/protos")
        pts, counts, idx = rock(2, 2)
        add_mesh(stage, "/World/forest/protos/tree/protos/leaf", pts * 0.2, counts, idx, color=(0.2, 0.6, 0.2))
        add_mesh(stage, "/World/forest/protos/tree/protos/trunk", pts * np.array([0.3, 3, 0.3], dtype=np.float32) +
                 np.array([0, 3, 0], dtype=np.float32), counts, idx, color=(0.4, 0.3, 0.2))
        tree.CreatePrototypesRel().SetTargets([Sdf.Path("/World/forest/protos/tree/protos/leaf"),
                                               Sdf.Path("/World/forest/protos/tree/protos/trunk")])
        rng = np.random.default_rng(4)
        d = rng.normal(size=(leaves, 3))
        d = d / np.linalg.norm(d, axis=1, keepdims=True) * rng.uniform(0.5, 2.0, (leaves, 1)) + np.array([0, 6.5, 0])
        pos = np.concatenate([d, [[0, 0, 0]]]).astype(np.float32)
        tree.CreatePositionsAttr(Vt.Vec3fArray.FromNumpy(pos))
        tree.CreateProtoIndicesAttr(Vt.IntArray([0] * leaves + [1]))
        UsdGeom.PrimvarsAPI(tree).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
            Vt.Vec3fArray.FromNumpy(np.concatenate([rng.uniform([0.1, 0.4, 0.05], [0.4, 0.8, 0.2], (leaves, 3)),
                                                    [[0.4, 0.3, 0.2]]]).astype(np.float32)))
        forest.CreatePrototypesRel().SetTargets([Sdf.Path("/World/forest/protos/tree")])
        side = int(np.ceil(np.sqrt(trees)))
        fpos = np.array([((t % side - side / 2) * 8.0, 0, (t // side - side / 2) * 8.0) for t in range(trees)], dtype=np.float32)
        forest.CreatePositionsAttr(Vt.Vec3fArray.FromNumpy(fpos))
        forest.CreateProtoIndicesAttr(Vt.IntArray([0] * trees))
        add_mesh(stage, "/World/ground", *grid_mesh(4, size=side * 8.0 + 20, wave=0)[:3], color=(0.3, 0.3, 0.3))
    return build


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out")
    parser.add_argument("scenes", nargs="*")
    parser.add_argument("--scale", type=float, default=1.0, help="multiplies the counts")
    args = parser.parse_args()
    s = args.scale
    n = lambda count: max(1, int(count * s))
    os.makedirs(args.out, exist_ok=True)
    scenes = {
        "polys5m": (polys(n(500), 10000), look_at((0, 120, 260), (0, 0, 0))),
        "polys20m": (polys(n(200), 100000), look_at((0, 90, 200), (0, 0, 0))),
        "polys50m": (polys(n(250), 100000, giant=n(25000000)), look_at((0, 100, 220), (0, 0, 0))),
        "instances1m": (instances(n(1000000)), look_at((0, 60, 420), (0, 0, 0))),
        "deep": (deep(n(20000)), look_at((0, 25, 45), (0, 0, 0))),
        "materials2k": (materials(n(2000)), look_at((0, 90, 150), (0, 0, 0))),
        "subd_cage": (subd_cage(n(250000)), look_at((0, 30, 60), (0, 0, 0))),
        "primvars": (primvars(n(2000000)), look_at((0, 30, 50), (0, 0, 0))),
        "nested": (nested(n(400), 500), look_at((0, 60, 200), (0, 0, 0))),
    }
    for name in args.scenes or scenes:
        build, camera = scenes[name]
        write(args.out, name, build, camera)


if __name__ == "__main__":
    main()
