# SPDX-License-Identifier: Apache-2.0
"""A bird-like body covered in thousands of feathers, for the hair and feathers QA campaign.
No third-party data: the feather shapes and the textures are made here.

    hython tools/make_feather_creature.py <out.usd[c]> [--mode curves|cards|instanced-cards|instanced-curves]
                                          [--feathers 5000] [--barbs 40] [--shader hair|translucent|iridescent]
                                          [--texture-size 1024] [--samples 32]

curves            every feather is BasisCurves: a rachis and its barbs (cubic B-spline barbs, tapering widths), in one prim
cards             every feather is a card (a bent quad strip with uv) with an alpha-cutout texture (opacityThreshold)
instanced-cards   a PointInstancer of 8 card prototypes over the body
instanced-curves  a PointInstancer of 8 curve feathers (rachis and barbs) over the body
"""
import argparse
import math
import os

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdRender, UsdShade, Vt

AXES = np.array([0.55, 0.35, 0.32])


def body(theta, phi):
    st, ct = np.sin(theta), np.cos(theta)
    d = np.stack([ct, st * np.cos(phi), st * np.sin(phi)], axis=-1)
    return d * AXES


def frames(theta, phi):
    """Position, outward normal and the direction a feather lies (backwards, -x, along the surface)"""
    p = body(theta, phi)
    n = p / AXES ** 2
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    back = np.array([-1.0, 0.0, 0.0]) - n * (-n[..., :1])
    back /= np.maximum(np.linalg.norm(back, axis=-1, keepdims=True), 1e-6)
    return p, n, back


def feather_curves(rng, length, barbs, segs=6):
    """One feather in its own frame (rachis +y, vane in xy, +z out): rachis points, barbs (barbs*2, segs, 3), widths"""
    t = np.linspace(0, 1, 9)
    rachis = np.stack([0.02 * np.sin(t * 2), t, 0.06 * t * t], axis=-1) * length
    rw = np.linspace(0.012, 0.002, 9) * length
    out = []
    for side in (-1, 1):
        for i in range(barbs):
            s = 0.12 + 0.86 * i / barbs
            vane = length * 0.22 * math.sin(math.pi * min(s * 1.05, 1.0)) ** 0.7 * (1.0 if side > 0 else 0.8)
            root = np.array([0.02 * math.sin(s * 2), s, 0.06 * s * s]) * length
            u = np.linspace(0, 1, segs)[:, None]
            pts = root + np.concatenate([side * vane * u, vane * 0.55 * u ** 1.3 + 0 * u, -0.05 * vane * u * u], axis=1)
            pts += rng.normal(0, 0.002 * length, pts.shape) * u
            out.append(pts)
    return rachis, rw, np.array(out)


def card_mesh(length, width, rows=6):
    """A quad strip along +y, slightly bent out of the plane, uv over the card"""
    pts, uvs = [], []
    for r in range(rows + 1):
        v = r / rows
        for c in range(3):
            u = c / 2
            x = (u - 0.5) * width
            pts.append((x, v * length, 0.08 * length * v * v + 0.1 * width * (u - 0.5) ** 2))
            uvs.append((u, v))
    counts, idx = [], []
    for r in range(rows):
        for c in range(2):
            a = r * 3 + c
            counts.append(4)
            idx += [a, a + 1, a + 4, a + 3]
    return np.array(pts, np.float32), np.array(uvs, np.float32), counts, idx


def feather_texture(path, size):
    """RGBA feather: a vane silhouette (alpha), the rachis, barb stripes and a dark tip band; written with OpenImageIO"""
    import OpenImageIO as oiio
    h, w = size * 2, size
    v, u = np.mgrid[0:h, 0:w].astype(np.float32)
    v = 1 - v / (h - 1)
    u = u / (w - 1) - 0.5
    halfwidth = 0.48 * np.sin(np.pi * np.clip(v * 1.02, 0, 1)) ** 0.6
    inside = np.abs(u) < halfwidth
    stripes = 0.5 + 0.5 * np.sin((v * 140 + np.abs(u) * 60) * 2 * np.pi / 3)
    # ragged edge: gaps between barb groups
    ragged = (np.sin(v * 60 + np.sign(u) * 2) > -0.75) | (np.abs(u) < halfwidth * 0.8)
    alpha = (inside & ragged).astype(np.float32)
    rachis = np.abs(u) < 0.012
    alpha[rachis & (v < 0.98)] = 1
    base = np.array([0.45, 0.32, 0.2])
    tip = np.array([0.08, 0.07, 0.06])
    band = np.clip((v - 0.75) / 0.1, 0, 1)[..., None]
    rgb = base * (1 - band) + tip * band
    rgb = rgb * (0.75 + 0.25 * stripes[..., None])
    rgb[rachis] = (0.85, 0.8, 0.7)
    img = np.concatenate([rgb, alpha[..., None]], axis=-1).astype(np.float32)
    out = oiio.ImageOutput.create(path)
    spec = oiio.ImageSpec(w, h, 4, oiio.UINT8)
    out.open(path, spec)
    out.write_image(img)
    out.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--mode", default="curves", choices=["curves", "cards", "instanced-cards", "instanced-curves"])
    ap.add_argument("--feathers", type=int, default=5000)
    ap.add_argument("--barbs", type=int, default=40)
    ap.add_argument("--shader", default="hair", choices=["hair", "translucent", "iridescent"])
    ap.add_argument("--texture-size", type=int, default=1024)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--res", default="960x540")
    ap.add_argument("--curve-style", type=int, help="curves mode: Karma's Render Curves As (2: barbs as ribbons facing the vane's normal)")
    a = ap.parse_args()
    rng = np.random.default_rng(3)

    stage = Usd.Stage.CreateNew(a.out)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    stage.SetStartTimeCode(1)
    stage.SetEndTimeCode(1)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    bird = UsdGeom.Xform.Define(stage, "/World/bird")
    bird.AddTranslateOp().Set(Gf.Vec3d(0, 0.45, 0))

    # Body
    nt, nphi = 48, 96
    th = np.linspace(0, math.pi, nt + 1)
    ph = np.linspace(0, 2 * math.pi, nphi, endpoint=False)
    T, P = np.meshgrid(th, ph, indexing="ij")
    bp = body(T, P).reshape(-1, 3) * 0.97
    faces = []
    for i in range(nt):
        for j in range(nphi):
            j1 = (j + 1) % nphi
            faces += [i * nphi + j, i * nphi + j1, (i + 1) * nphi + j1, (i + 1) * nphi + j]
    skin = UsdGeom.Mesh.Define(stage, "/World/bird/skin")
    skin.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(bp.astype(np.float32)))
    skin.CreateFaceVertexCountsAttr([4] * (nt * nphi))
    skin.CreateFaceVertexIndicesAttr(faces)
    skin.CreateSubdivisionSchemeAttr("none")

    # Feather placements: front to back so that later feathers lie over earlier ones
    n = a.feathers
    u = rng.uniform(-0.97, 0.9, n)
    theta = np.sort(np.arccos(u))[::-1]  # back (theta ~ pi) first
    phi = rng.uniform(0, 2 * math.pi, n)
    pos, nrm, back = frames(theta, phi)
    length = rng.uniform(0.09, 0.14, n) * (1 + 0.8 * (np.cos(theta) < -0.7))
    # frame: y along `back` lifted a little off the surface, z the normal
    yaxis = back * 0.94 + nrm * 0.34
    yaxis /= np.linalg.norm(yaxis, axis=-1, keepdims=True)
    xaxis = np.cross(yaxis, nrm)
    xaxis /= np.linalg.norm(xaxis, axis=-1, keepdims=True)
    zaxis = np.cross(xaxis, yaxis)

    mats = UsdGeom.Scope.Define(stage, "/World/M")
    tex_dir = os.path.dirname(os.path.abspath(a.out))
    tex = os.path.join(tex_dir, f"feather_{a.texture_size}.png")
    if "cards" in a.mode and not os.path.exists(tex):
        feather_texture(tex, a.texture_size)

    def feather_material(path, cards):
        m = UsdShade.Material.Define(stage, path)
        if a.shader == "hair" and not cards:
            h = UsdShade.Shader.Define(stage, path + "/h")
            h.CreateIdAttr("kma_hair")
            h.CreateInput("melanin", Sdf.ValueTypeNames.Float).Set(0.55)
            o = h.CreateOutput("out", Sdf.ValueTypeNames.Token)
            m.CreateOutput("kma:surface", Sdf.ValueTypeNames.Token).ConnectToSource(o)
            m.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(o)
            return m
        if a.shader == "hair":
            s = UsdShade.Shader.Define(stage, path + "/s")
            s.CreateIdAttr("UsdPreviewSurface")
            if cards:
                st = UsdShade.Shader.Define(stage, path + "/st")
                st.CreateIdAttr("UsdPrimvarReader_float2")
                st.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
                t = UsdShade.Shader.Define(stage, path + "/tex")
                t.CreateIdAttr("UsdUVTexture")
                t.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(os.path.basename(tex))
                t.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(st.ConnectableAPI(), "result")
                t.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
                s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(t.ConnectableAPI(), "rgb")
                s.CreateInput("opacity", Sdf.ValueTypeNames.Float).ConnectToSource(t.ConnectableAPI(), "a")
                s.CreateInput("opacityThreshold", Sdf.ValueTypeNames.Float).Set(0.5)
            else:
                s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.4, 0.3, 0.2))
            s.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.55)
            m.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
            return m
        # MaterialX standard_surface: thin-walled translucency, or a thin film over a dark base (iridescence)
        ss = UsdShade.Shader.Define(stage, path + "/ss")
        ss.CreateIdAttr("ND_standard_surface_surfaceshader")
        if a.shader == "translucent":
            ss.CreateInput("base_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.85, 0.75, 0.55))
            ss.CreateInput("thin_walled", Sdf.ValueTypeNames.Bool).Set(True)
            ss.CreateInput("subsurface", Sdf.ValueTypeNames.Float).Set(0.6)
            ss.CreateInput("subsurface_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.9, 0.7, 0.4))
            ss.CreateInput("specular_roughness", Sdf.ValueTypeNames.Float).Set(0.5)
        else:
            ss.CreateInput("base_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.03, 0.03, 0.04))
            ss.CreateInput("specular_roughness", Sdf.ValueTypeNames.Float).Set(0.25)
            ss.CreateInput("thin_film_thickness", Sdf.ValueTypeNames.Float).Set(450.0)
            ss.CreateInput("thin_film_IOR", Sdf.ValueTypeNames.Float).Set(1.6)
        if cards:
            st = UsdShade.Shader.Define(stage, path + "/st")
            st.CreateIdAttr("ND_geompropvalue_vector2")
            st.CreateInput("geomprop", Sdf.ValueTypeNames.String).Set("st")
            st.CreateOutput("out", Sdf.ValueTypeNames.Float2)
            ex = UsdShade.Shader.Define(stage, path + "/alpha")
            ex.CreateIdAttr("ND_image_vector4")
            ex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(os.path.basename(tex))
            ex.CreateInput("texcoord", Sdf.ValueTypeNames.Float2).ConnectToSource(st.ConnectableAPI(), "out")
            ex.CreateOutput("out", Sdf.ValueTypeNames.Float4)
            sep = UsdShade.Shader.Define(stage, path + "/sep")
            sep.CreateIdAttr("ND_separate4_vector4")
            sep.CreateInput("in", Sdf.ValueTypeNames.Float4).ConnectToSource(ex.ConnectableAPI(), "out")
            sep.CreateOutput("outw", Sdf.ValueTypeNames.Float)
            gt = UsdShade.Shader.Define(stage, path + "/cut")
            gt.CreateIdAttr("ND_ifgreater_color3")
            gt.CreateInput("value1", Sdf.ValueTypeNames.Float).ConnectToSource(sep.ConnectableAPI(), "outw")
            gt.CreateInput("value2", Sdf.ValueTypeNames.Float).Set(0.5)
            gt.CreateInput("in1", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(1, 1, 1))
            gt.CreateInput("in2", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0, 0, 0))
            gt.CreateOutput("out", Sdf.ValueTypeNames.Color3f)
            ss.CreateInput("opacity", Sdf.ValueTypeNames.Color3f).ConnectToSource(gt.ConnectableAPI(), "out")
        o = ss.CreateOutput("out", Sdf.ValueTypeNames.Token)
        m.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(o)
        return m

    curves_mode = "curves" in a.mode
    mat = feather_material("/World/M/feather", not curves_mode)
    segs_total = 0
    if a.mode in ("curves", "cards"):
        if a.mode == "curves":
            all_pts, counts, widths, normals = [], [], [], []
            for f in range(n):
                rachis, rw, barbs = feather_curves(rng, length[f], a.barbs)
                R = np.stack([xaxis[f], yaxis[f], zaxis[f]], axis=0)
                all_pts.append(rachis @ R + pos[f])
                counts.append(len(rachis))
                widths.append(rw)
                normals.append(np.repeat(zaxis[f][None], len(rachis), 0))
                bw = np.linspace(0.0035, 0.0008, barbs.shape[1]) * length[f]
                for b in barbs:
                    all_pts.append(b @ R + pos[f])
                    counts.append(len(b))
                    widths.append(bw)
                    normals.append(np.repeat(zaxis[f][None], len(b), 0))
            pts = np.concatenate(all_pts).astype(np.float32)
            c = UsdGeom.BasisCurves.Define(stage, "/World/bird/feathers")
            c.CreateTypeAttr("cubic")
            c.CreateBasisAttr("bspline")
            c.CreateWrapAttr("pinned")
            c.CreateCurveVertexCountsAttr(counts)
            c.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
            c.CreateWidthsAttr(Vt.FloatArray.FromNumpy(np.concatenate(widths).astype(np.float32)))
            c.SetWidthsInterpolation(UsdGeom.Tokens.vertex)
            segs_total = int(sum(k - 1 for k in counts))
            if a.curve_style is not None:
                c.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(np.concatenate(normals).astype(np.float32)))
                c.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
                UsdGeom.PrimvarsAPI(c.GetPrim()).CreatePrimvar("karma:object:curve_style", Sdf.ValueTypeNames.Int,
                                                               UsdGeom.Tokens.constant).Set(a.curve_style)
        else:
            cp, cuv, cc, ci = card_mesh(1.0, 0.45)
            pts, uvs, counts, idx = [], [], [], []
            for f in range(n):
                R = np.stack([xaxis[f], yaxis[f], zaxis[f]], axis=0)
                pts.append((cp * length[f]) @ R + pos[f])
                uvs.append(cuv)
                counts += cc
                idx += [i + f * len(cp) for i in ci]
            c = UsdGeom.Mesh.Define(stage, "/World/bird/feathers")
            c.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(np.concatenate(pts).astype(np.float32)))
            c.CreateFaceVertexCountsAttr(counts)
            c.CreateFaceVertexIndicesAttr(idx)
            c.CreateSubdivisionSchemeAttr("none")
            c.CreateDoubleSidedAttr(True)
            UsdGeom.PrimvarsAPI(c.GetPrim()).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex).Set(
                Vt.Vec2fArray.FromNumpy(np.concatenate(uvs)))
        UsdShade.MaterialBindingAPI.Apply(c.GetPrim()).Bind(mat)
    else:
        inst = UsdGeom.PointInstancer.Define(stage, "/World/bird/feathers")
        protos = []
        for k in range(8):
            path = f"/World/bird/feathers/protos/p{k}"
            if curves_mode:
                rachis, rw, barbs = feather_curves(rng, 1.0, a.barbs)
                c = UsdGeom.BasisCurves.Define(stage, path)
                c.CreateTypeAttr("cubic")
                c.CreateBasisAttr("bspline")
                c.CreateWrapAttr("pinned")
                pts = np.concatenate([rachis] + list(barbs)).astype(np.float32)
                c.CreateCurveVertexCountsAttr([len(rachis)] + [barbs.shape[1]] * len(barbs))
                c.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
                bw = np.tile(np.linspace(0.0035, 0.0008, barbs.shape[1]), len(barbs))
                c.CreateWidthsAttr(Vt.FloatArray.FromNumpy(np.concatenate([rw, bw]).astype(np.float32)))
                c.SetWidthsInterpolation(UsdGeom.Tokens.vertex)
                segs_total += (len(rachis) - 1 + len(barbs) * (barbs.shape[1] - 1))
            else:
                cp, cuv, cc, ci = card_mesh(1.0, 0.4 + 0.03 * k)
                c = UsdGeom.Mesh.Define(stage, path)
                c.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(cp))
                c.CreateFaceVertexCountsAttr(cc)
                c.CreateFaceVertexIndicesAttr(ci)
                c.CreateSubdivisionSchemeAttr("none")
                c.CreateDoubleSidedAttr(True)
                UsdGeom.PrimvarsAPI(c.GetPrim()).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex).Set(
                    Vt.Vec2fArray.FromNumpy(cuv))
            UsdShade.MaterialBindingAPI.Apply(c.GetPrim()).Bind(mat)
            protos.append(path)
        inst.CreatePrototypesRel().SetTargets(protos)
        inst.CreateProtoIndicesAttr(Vt.IntArray.FromNumpy(rng.integers(0, 8, n).astype(np.int32)))
        inst.CreatePositionsAttr(Vt.Vec3fArray.FromNumpy(pos.astype(np.float32)))
        quats = []
        for f in range(n):
            m = Gf.Matrix3d(*xaxis[f], *yaxis[f], *zaxis[f])
            q = m.ExtractRotation().GetQuat()
            quats.append(Gf.Quath(q.GetReal(), Gf.Vec3h(q.GetImaginary())))
        inst.CreateOrientationsAttr(quats)
        inst.CreateScalesAttr(Vt.Vec3fArray.FromNumpy(np.repeat(length[:, None], 3, axis=1).astype(np.float32)))
        segs_total *= n / 8

    skin_mat = UsdShade.Material.Define(stage, "/World/M/skin")
    s = UsdShade.Shader.Define(stage, "/World/M/skin/s")
    s.CreateIdAttr("UsdPreviewSurface")
    s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.3, 0.22, 0.18))
    skin_mat.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(skin.GetPrim()).Bind(skin_mat)
    floor = UsdGeom.Mesh.Define(stage, "/World/floor")
    floor.CreatePointsAttr([(-4, 0, -4), (4, 0, -4), (4, 0, 4), (-4, 0, 4)])
    floor.CreateFaceVertexCountsAttr([4])
    floor.CreateFaceVertexIndicesAttr([0, 3, 2, 1])
    UsdShade.MaterialBindingAPI.Apply(floor.GetPrim()).Bind(skin_mat)

    dome = UsdLux.DomeLight.Define(stage, "/World/lights/dome")
    dome.CreateIntensityAttr(0.35)
    key = UsdLux.DistantLight.Define(stage, "/World/lights/key")
    key.CreateIntensityAttr(2.5)
    key.CreateAngleAttr(2.0)
    key.AddRotateXYZOp().Set(Gf.Vec3f(-45, -35, 0))
    rim = UsdLux.DistantLight.Define(stage, "/World/lights/rim")
    rim.CreateIntensityAttr(3.0)
    rim.CreateAngleAttr(2.0)
    rim.AddRotateXYZOp().Set(Gf.Vec3f(-20, 160, 0))
    cam = UsdGeom.Camera.Define(stage, "/World/cam")
    cam.CreateFocalLengthAttr(35)
    cam.CreateHorizontalApertureAttr(36)
    cam.CreateVerticalApertureAttr(20.25)
    cam.AddTranslateOp().Set(Gf.Vec3d(0.45, 0.75, 1.6))
    cam.AddRotateXYZOp().Set(Gf.Vec3f(-10, 16, 0))

    w, h = (int(v) for v in a.res.split("x"))
    settings = UsdRender.Settings.Define(stage, "/Render/settings")
    settings.CreateResolutionAttr(Gf.Vec2i(w, h))
    settings.CreateCameraRel().SetTargets(["/World/cam"])
    settings.GetPrim().CreateAttribute("cycles:samples", Sdf.ValueTypeNames.Int).Set(a.samples)
    settings.GetPrim().CreateAttribute("karma:global:pathtracedsamples", Sdf.ValueTypeNames.Int).Set(a.samples)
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
    print(f"{a.out}: {n} feathers, mode {a.mode}, {int(segs_total)} curve segments")


if __name__ == "__main__":
    main()
