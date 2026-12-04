# SPDX-License-Identifier: Apache-2.0
"""Production-size fur groom on a creature-like body, for the hair and feathers QA campaign.

Builds a stage with a lumpy body (a subdivided ellipsoid with baked bumps), guide hairs combed back and bent by gravity, and child
hairs clumped to their guides: vertex widths tapering from root to tip, a root-to-tip colour in displayColor (vertex), the root's uv
and the clump id per curve (uniform), the kma_hair shader tinted by that colour, a dome, a key and a rim light, and a 960x540 camera.
No third-party data. Run with hython (or a python with pxr and numpy):

    hython tools/make_groom_creature.py <out.usd[c]> [--segments 1e6] [--per-hair 10] [--basis linear|bspline]
                                        [--guides] [--motion] [--material kma_hair|chiang|preview] [--width 0.0012]

--segments is the number of hair segments of the children (hairs = segments / per-hair). --motion writes the points at frames 1 and 2
(the body runs forward and the fur sways), with a shutter of half a frame.
"""
import argparse
import math
import sys

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdRender, UsdShade, Vt

AXES = np.array([1.0, 0.62, 0.55])  # the body's half lengths (x forward)


def body(theta, phi):
    """Point on the body for polar angle theta (0..pi, from +x) and azimuth phi; bumps baked into the radius"""
    st, ct = np.sin(theta), np.cos(theta)
    d = np.stack([ct, st * np.cos(phi), st * np.sin(phi)], axis=-1)
    r = 1.0 + 0.06 * np.sin(5 * theta) * np.cos(3 * phi) + 0.03 * np.sin(11 * theta + 2) * np.sin(7 * phi + 1)
    return d * AXES * r[..., None]


def normal(theta, phi):
    e = 1e-4
    a = body(theta + e, phi) - body(theta - e, phi)
    b = body(theta, phi + e) - body(theta, phi - e)
    n = np.cross(a, b)
    bad = np.linalg.norm(n, axis=-1) < 1e-12
    n[bad] = body(theta[bad], phi[bad])
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # outwards
    flip = (n * body(theta, phi)).sum(-1) < 0
    n[flip] *= -1
    return n


def roots(count, rng):
    """Area-uniform (roughly) roots, away from the poles where the strands would cross"""
    u = rng.uniform(np.cos(math.pi - 0.12), np.cos(0.12), count)
    return np.arccos(u), rng.uniform(0, 2 * math.pi, count)


def grow(root, nrm, length, segs, comb, sway):
    """Strand points (n, segs+1, 3): out along the normal, combed back (-x) and down by gravity"""
    t = np.linspace(0, 1, segs + 1)[None, :, None]
    back = np.array([-1.0, 0.0, 0.0]) * comb[:, None]
    down = np.array([0.0, -1.0, 0.0])
    direction = nrm[:, None, :] * (1 - 0.6 * t) + back[:, None, :] * t + down * 0.35 * t * t + sway[:, None, :] * t
    direction /= np.linalg.norm(direction, axis=-1, keepdims=True)
    step = direction * (length[:, None, None] / segs)
    pts = np.concatenate([np.zeros_like(step[:, :1]), np.cumsum(step[:, :-1], axis=1)], axis=1)
    return root[:, None, :] + pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--segments", type=float, default=1e6)
    ap.add_argument("--per-hair", type=int, default=10)
    ap.add_argument("--basis", default="linear", choices=["linear", "bspline", "catmullRom"])
    ap.add_argument("--guides", action="store_true", help="also render the guide curves")
    ap.add_argument("--motion", action="store_true")
    ap.add_argument("--material", default="kma_hair", choices=["kma_hair", "chiang", "preview"])
    ap.add_argument("--width", type=float, default=0.0012, help="root width; the tip is a sixth of it")
    ap.add_argument("--length", type=float, default=0.07)
    ap.add_argument("--resolution", default="960x540")
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--melanin", type=float, default=0.2)
    ap.add_argument("--curve-style", type=int, help="Karma's Render Curves As: 0 ribbons facing the camera, 1 round, 2 oriented")
    ap.add_argument("--no-tint", action="store_true", help="kma_hair's colour from the melanin only")
    a = ap.parse_args()

    rng = np.random.default_rng(7)
    segs = a.per_hair
    hairs = int(a.segments) // segs
    nguides = max(200, hairs // 400)

    stage = Usd.Stage.CreateNew(a.out)
    stage.SetMetadata("metersPerUnit", 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    stage.SetStartTimeCode(1)
    stage.SetEndTimeCode(2 if a.motion else 1)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())

    # Body mesh
    nt, nphi = 96, 192
    th = np.linspace(0, math.pi, nt + 1)
    ph = np.linspace(0, 2 * math.pi, nphi, endpoint=False)
    T, P = np.meshgrid(th, ph, indexing="ij")
    bp = body(T, P).reshape(-1, 3)
    faces = []
    for i in range(nt):
        for j in range(nphi):
            j1 = (j + 1) % nphi
            faces.append([i * nphi + j, i * nphi + j1, (i + 1) * nphi + j1, (i + 1) * nphi + j])
    skin = UsdGeom.Mesh.Define(stage, "/World/creature/skin")
    skin.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(bp.astype(np.float32)))
    skin.CreateFaceVertexCountsAttr([4] * len(faces))
    skin.CreateFaceVertexIndicesAttr(np.array(faces, dtype=np.int32).ravel().tolist())
    skin.CreateSubdivisionSchemeAttr("none")

    # Guides on a jittered grid of (cos theta, phi) so a child finds its guide by its cell
    gu = int(math.sqrt(nguides / 2)) or 1
    gv = 2 * gu
    cu = np.linspace(np.cos(0.12), np.cos(math.pi - 0.12), gu + 1)
    gc = (np.arange(gu)[:, None] + rng.uniform(0.3, 0.7, (gu, gv)))
    gtheta = np.arccos(np.interp(gc.ravel(), np.arange(gu + 1), cu))
    gphi = ((np.arange(gv)[None, :] + rng.uniform(0.3, 0.7, (gu, gv))) / gv * 2 * math.pi).ravel()
    ng = gtheta.size
    glen = a.length * rng.uniform(0.7, 1.3, ng) * (1.0 + 0.6 * (np.cos(gtheta) < -0.6))  # longer on the hind end
    gcomb = rng.uniform(0.6, 1.2, ng)
    gsway = rng.normal(0, 0.15, (ng, 3))
    groot = body(gtheta, gphi)
    gnrm = normal(gtheta, gphi)
    guides = grow(groot, gnrm, glen, segs, gcomb, gsway)

    def child_points(ctheta, cphi, frizz, phase=0.0):
        cu_idx = np.clip(np.searchsorted(-cu, -np.cos(ctheta)) - 1, 0, gu - 1)
        cv_idx = np.clip((cphi / (2 * math.pi) * gv).astype(int), 0, gv - 1)
        g = cu_idx * gv + cv_idx
        root = body(ctheta, cphi)
        nrm = normal(ctheta, cphi)
        sway = gsway[g] + np.array([0.0, 0.0, 0.25 * math.sin(phase)])
        own = grow(root, nrm, glen[g] * frizz[:, 0], segs, gcomb[g], sway)
        # clump: towards the guide's offset curve along the length
        t = np.linspace(0, 1, segs + 1)[None, :, None]
        guide = guides[g] if phase == 0.0 else grow(groot[g], gnrm[g], glen[g], segs, gcomb[g], sway)
        target = guide - guide[:, :1] + root[:, None, :]
        clump = 0.55 * t ** 1.5
        p = own * (1 - clump) + (target * 0.3 + guide * 0.7) * clump
        p += frizz[:, None, 1:4] * 0.004 * np.sin(t * 9 + frizz[:, None, 4:5] * 6)
        return p.astype(np.float32), g

    ctheta, cphi = roots(hairs, rng)
    frizz = np.concatenate([rng.uniform(0.75, 1.1, (hairs, 1)), rng.normal(0, 1, (hairs, 3)), rng.uniform(0, 1, (hairs, 1))], axis=1)
    chunk = 200000
    pts, clump_ids = [], []
    for s in range(0, hairs, chunk):
        p, g = child_points(ctheta[s:s + chunk], cphi[s:s + chunk], frizz[s:s + chunk])
        pts.append(p.reshape(-1, 3))
        clump_ids.append(g.astype(np.int32))
    pts = np.concatenate(pts)
    clump_ids = np.concatenate(clump_ids)

    def curves(path, points, n, ids, uvs):
        c = UsdGeom.BasisCurves.Define(stage, path)
        c.CreateTypeAttr("linear" if a.basis == "linear" else "cubic")
        if a.basis != "linear":
            c.CreateBasisAttr(a.basis)
            c.CreateWrapAttr("pinned")
        c.CreateCurveVertexCountsAttr(Vt.IntArray.FromNumpy(np.full(n, segs + 1, dtype=np.int32)))
        c.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points))
        t = np.tile(np.linspace(0, 1, segs + 1, dtype=np.float32), n)
        c.CreateWidthsAttr(Vt.FloatArray.FromNumpy((a.width * (1 - t * 5 / 6)).astype(np.float32)))
        c.SetWidthsInterpolation(UsdGeom.Tokens.vertex)
        root_col = np.array([0.32, 0.2, 0.11], np.float32)
        tip_col = np.array([0.85, 0.72, 0.5], np.float32)
        col = root_col[None] * (1 - t[:, None]) + tip_col[None] * t[:, None]
        pv = UsdGeom.PrimvarsAPI(c.GetPrim())
        dc = pv.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex)
        dc.Set(Vt.Vec3fArray.FromNumpy(col.astype(np.float32)))
        pv.CreatePrimvar("clumpid", Sdf.ValueTypeNames.IntArray, UsdGeom.Tokens.uniform).Set(Vt.IntArray.FromNumpy(ids))
        pv.CreatePrimvar("uv", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.uniform).Set(Vt.Vec2fArray.FromNumpy(uvs))
        return c

    def uv_of(theta, phi):
        return np.stack([phi / (2 * math.pi), 1 - theta / math.pi], axis=-1).astype(np.float32)

    fur = curves("/World/creature/fur", pts, hairs, clump_ids, uv_of(ctheta, cphi))
    if a.curve_style is not None:
        UsdGeom.PrimvarsAPI(fur.GetPrim()).CreatePrimvar("karma:object:curve_style", Sdf.ValueTypeNames.Int,
                                                         UsdGeom.Tokens.constant).Set(a.curve_style)
    if a.motion:
        # frame 2: the creature 0.15 forward, the fur swaying sideways (a second evaluation of the children)
        moved = []
        for s in range(0, hairs, chunk):
            p, _ = child_points(ctheta[s:s + chunk], cphi[s:s + chunk], frizz[s:s + chunk], phase=1.0)
            moved.append(p.reshape(-1, 3))
        moved = np.concatenate(moved)
        fur.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(pts), 1)
        fur.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(moved), 2)
    if a.guides:
        curves("/World/creature/guides", guides.reshape(-1, 3).astype(np.float32), ng, np.arange(ng, dtype=np.int32), uv_of(gtheta, gphi))
    UsdGeom.Xform.Define(stage, "/World/creature")
    if a.motion:
        op = UsdGeom.Xformable(stage.GetPrimAtPath("/World/creature")).AddTranslateOp()
        op.Set(Gf.Vec3d(0, 0.8, 0), 1)
        op.Set(Gf.Vec3d(0.15, 0.8, 0), 2)
    else:
        UsdGeom.Xformable(stage.GetPrimAtPath("/World/creature")).AddTranslateOp().Set(Gf.Vec3d(0, 0.8, 0))

    # Materials
    mats = UsdGeom.Scope.Define(stage, "/World/M")
    skin_mat = UsdShade.Material.Define(stage, "/World/M/skin")
    ps = UsdShade.Shader.Define(stage, "/World/M/skin/s")
    ps.CreateIdAttr("UsdPreviewSurface")
    ps.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.25, 0.16, 0.12))
    ps.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.7)
    skin_mat.CreateSurfaceOutput().ConnectToSource(ps.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(skin.GetPrim()).Bind(skin_mat)

    hair_mat = UsdShade.Material.Define(stage, "/World/M/hair")
    if a.material == "preview":
        hs = UsdShade.Shader.Define(stage, "/World/M/hair/s")
        hs.CreateIdAttr("UsdPreviewSurface")
        rd = UsdShade.Shader.Define(stage, "/World/M/hair/cd")
        rd.CreateIdAttr("UsdPrimvarReader_float3")
        rd.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("displayColor")
        hs.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rd.ConnectableAPI(), "result")
        hs.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.5)
        hair_mat.CreateSurfaceOutput().ConnectToSource(hs.ConnectableAPI(), "surface")
    else:
        cd = UsdShade.Shader.Define(stage, "/World/M/hair/cd")
        cd.CreateIdAttr("ND_geompropvalue_color3")
        cd.CreateInput("geomprop", Sdf.ValueTypeNames.String).Set("displayColor")
        cd.CreateOutput("out", Sdf.ValueTypeNames.Color3f)
        if a.material == "kma_hair":
            hs = UsdShade.Shader.Define(stage, "/World/M/hair/h")
            hs.CreateIdAttr("kma_hair")
            hs.CreateInput("melanin", Sdf.ValueTypeNames.Float).Set(a.melanin)
            if not a.no_tint:
                hs.CreateInput("tint", Sdf.ValueTypeNames.Color3f).ConnectToSource(cd.ConnectableAPI(), "out")
            out = hs.CreateOutput("out", Sdf.ValueTypeNames.Token)
            hair_mat.CreateOutput("kma:surface", Sdf.ValueTypeNames.Token).ConnectToSource(out)
            hair_mat.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(out)
        else:
            ch = UsdShade.Shader.Define(stage, "/World/M/hair/ch")
            ch.CreateIdAttr("ND_chiang_hair_bsdf")
            ch.CreateInput("tint_R", Sdf.ValueTypeNames.Color3f).ConnectToSource(cd.ConnectableAPI(), "out")
            ch.CreateInput("tint_TT", Sdf.ValueTypeNames.Color3f).ConnectToSource(cd.ConnectableAPI(), "out")
            ch.CreateInput("tint_TRT", Sdf.ValueTypeNames.Color3f).ConnectToSource(cd.ConnectableAPI(), "out")
            ch.CreateOutput("out", Sdf.ValueTypeNames.Token)
            su = UsdShade.Shader.Define(stage, "/World/M/hair/surf")
            su.CreateIdAttr("ND_surface")
            su.CreateInput("bsdf", Sdf.ValueTypeNames.Token).ConnectToSource(ch.ConnectableAPI(), "out")
            out = su.CreateOutput("out", Sdf.ValueTypeNames.Token)
            hair_mat.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(out)
    UsdShade.MaterialBindingAPI.Apply(fur.GetPrim()).Bind(hair_mat)
    if a.guides:
        UsdShade.MaterialBindingAPI.Apply(stage.GetPrimAtPath("/World/creature/guides")).Bind(hair_mat)

    floor = UsdGeom.Mesh.Define(stage, "/World/floor")
    floor.CreatePointsAttr([(-6, 0, -6), (6, 0, -6), (6, 0, 6), (-6, 0, 6)])
    floor.CreateFaceVertexCountsAttr([4])
    floor.CreateFaceVertexIndicesAttr([0, 3, 2, 1])
    floor.CreateSubdivisionSchemeAttr("none")
    UsdShade.MaterialBindingAPI.Apply(floor.GetPrim()).Bind(skin_mat)

    # Lights: a dim dome, a warm key from the front left above, a cool rim from behind
    dome = UsdLux.DomeLight.Define(stage, "/World/lights/dome")
    dome.CreateIntensityAttr(0.35)
    key = UsdLux.DistantLight.Define(stage, "/World/lights/key")
    key.CreateIntensityAttr(2.5)
    key.CreateAngleAttr(2.0)
    key.CreateColorAttr(Gf.Vec3f(1.0, 0.93, 0.85))
    key.AddRotateXYZOp().Set(Gf.Vec3f(-45, -35, 0))
    rim = UsdLux.DistantLight.Define(stage, "/World/lights/rim")
    rim.CreateIntensityAttr(3.0)
    rim.CreateAngleAttr(2.0)
    rim.CreateColorAttr(Gf.Vec3f(0.8, 0.88, 1.0))
    rim.AddRotateXYZOp().Set(Gf.Vec3f(-20, 160, 0))

    cam = UsdGeom.Camera.Define(stage, "/World/cam")
    cam.CreateFocalLengthAttr(35)
    cam.CreateHorizontalApertureAttr(36)
    cam.CreateVerticalApertureAttr(20.25)
    cam.AddTranslateOp().Set(Gf.Vec3d(0.9, 1.35, 3.4))
    cam.AddRotateXYZOp().Set(Gf.Vec3f(-10, 14, 0))

    w, h = (int(v) for v in a.resolution.split("x"))
    UsdGeom.Scope.Define(stage, "/Render")
    settings = UsdRender.Settings.Define(stage, "/Render/settings")
    settings.CreateResolutionAttr(Gf.Vec2i(w, h))
    settings.CreateCameraRel().SetTargets(["/World/cam"])
    settings.GetPrim().CreateAttribute("cycles:samples", Sdf.ValueTypeNames.Int).Set(a.samples)
    settings.GetPrim().CreateAttribute("karma:global:pathtracedsamples", Sdf.ValueTypeNames.Int).Set(a.samples)
    if a.motion:
        settings.GetPrim().CreateAttribute("karma:global:enablemblur", Sdf.ValueTypeNames.Bool).Set(True)
        cam.CreateShutterOpenAttr(0.0)
        cam.CreateShutterCloseAttr(0.5)
    product = UsdRender.Product.Define(stage, "/Render/product")
    settings.CreateProductsRel().SetTargets(["/Render/product"])
    var = UsdRender.Var.Define(stage, "/Render/product/color")
    var.CreateDataTypeAttr("color4f")
    var.CreateSourceNameAttr("color")
    var.CreateSourceTypeAttr("raw")
    var.GetPrim().CreateAttribute("driver:parameters:aov:husk:name", Sdf.ValueTypeNames.String).Set("color")
    product.CreateOrderedVarsRel().SetTargets(["/Render/product/color"])
    stage.SetMetadata("renderSettingsPrimPath", "/Render/settings")
    stage.GetRootLayer().Save()
    print(f"{a.out}: {hairs} hairs, {hairs * segs} segments, {pts.shape[0]} points, {ng} guides")


if __name__ == "__main__":
    main()
