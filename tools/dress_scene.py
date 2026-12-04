# SPDX-License-Identifier: Apache-2.0
"""Wraps a converted production asset (tools/hip_to_usd.py) into a renderable stage for the hair and feathers QA campaign: the
asset as a sublayer, a camera that frames its bounds, a dim dome with a key and a rim light, kma_hair on every BasisCurves that has
no material, a grey surface on every mesh that has none, and RenderSettings for husk (Cycles and Karma).

    hython tools/dress_scene.py <asset.usd> <out.usda> [--res 960x540] [--samples 32] [--frame F] [--view front|side|three]
                                [--hair kma_hair|chiang|none] [--melanin 0.4] [--shutter 0.5] [--zoom 1]
"""
import argparse
import math
import os

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdRender, UsdShade


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asset")
    ap.add_argument("out")
    ap.add_argument("--res", default="960x540")
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--frame", type=float)
    ap.add_argument("--view", default="three")
    ap.add_argument("--hair", default="kma_hair")
    ap.add_argument("--melanin", type=float, default=0.4)
    ap.add_argument("--shutter", type=float, default=0.0, help="shutter close in frames (0: no blur)")
    ap.add_argument("--zoom", type=float, default=1.0)
    ap.add_argument("--no-dome", action="store_true", help="no dome light: the alpha is the geometry's alone (Karma fills it under a dome)")
    ap.add_argument("--curves-unseen", action="store_true", help="curves hidden from the camera but casting shadows (rendervisibility -primary)")
    ap.add_argument("--hide", choices=["meshes", "curves"], help="make the asset's meshes or curves invisible (one part at a time)")
    a = ap.parse_args()

    stage = Usd.Stage.CreateNew(a.out)
    stage.GetRootLayer().subLayerPaths.append(os.path.relpath(a.asset, os.path.dirname(os.path.abspath(a.out))))
    src = Usd.Stage.Open(a.asset)
    UsdGeom.SetStageMetersPerUnit(stage, UsdGeom.GetStageMetersPerUnit(src))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.GetStageUpAxis(src))
    frame = a.frame if a.frame is not None else (src.GetStartTimeCode() if src.HasAuthoredTimeCodeRange() else 1)
    stage.SetStartTimeCode(frame)
    stage.SetEndTimeCode(frame)

    cache = UsdGeom.BBoxCache(Usd.TimeCode(frame), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    box = Gf.BBox3d()
    for root in src.GetPseudoRoot().GetChildren():
        box = Gf.BBox3d.Combine(box, cache.ComputeWorldBound(root))
    rng = box.ComputeAlignedRange()
    center, size = rng.GetMidpoint(), rng.GetSize()
    radius = max(size.GetLength() * 0.5, 1e-3)

    # Materials for what has none
    UsdGeom.Scope.Define(stage, "/QA")
    grey = UsdShade.Material.Define(stage, "/QA/grey")
    s = UsdShade.Shader.Define(stage, "/QA/grey/s")
    s.CreateIdAttr("UsdPreviewSurface")
    s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.35, 0.3, 0.27))
    s.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.6)
    grey.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
    hair = None
    if a.hair != "none":
        hair = UsdShade.Material.Define(stage, "/QA/hair")
        if a.hair == "kma_hair":
            h = UsdShade.Shader.Define(stage, "/QA/hair/h")
            h.CreateIdAttr("kma_hair")
            h.CreateInput("melanin", Sdf.ValueTypeNames.Float).Set(a.melanin)
            out = h.CreateOutput("out", Sdf.ValueTypeNames.Token)
            hair.CreateOutput("kma:surface", Sdf.ValueTypeNames.Token).ConnectToSource(out)
            hair.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(out)
        else:
            ch = UsdShade.Shader.Define(stage, "/QA/hair/ch")
            ch.CreateIdAttr("ND_chiang_hair_bsdf")
            ch.CreateInput("absorption_coefficient", Sdf.ValueTypeNames.Vector3f).Set(Gf.Vec3f(0.6, 1.2, 2.4))
            ch.CreateOutput("out", Sdf.ValueTypeNames.Token)
            su = UsdShade.Shader.Define(stage, "/QA/hair/surf")
            su.CreateIdAttr("ND_surface")
            su.CreateInput("bsdf", Sdf.ValueTypeNames.Token).ConnectToSource(ch.ConnectableAPI(), "out")
            hair.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(su.CreateOutput("out", Sdf.ValueTypeNames.Token))
    for prim in stage.Traverse():
        if (a.hide == "meshes" and prim.IsA(UsdGeom.Mesh)) or (a.hide == "curves" and prim.IsA(UsdGeom.BasisCurves)):
            UsdGeom.Imageable(prim).MakeInvisible()
        if a.curves_unseen and prim.IsA(UsdGeom.BasisCurves):
            UsdGeom.PrimvarsAPI(prim).CreatePrimvar("karma:object:rendervisibility", Sdf.ValueTypeNames.String,
                                                    UsdGeom.Tokens.constant).Set("-primary")
        if UsdShade.MaterialBindingAPI(prim).GetDirectBinding().GetMaterialPath():
            continue
        if prim.IsA(UsdGeom.BasisCurves) and hair:
            UsdShade.MaterialBindingAPI.Apply(prim).Bind(hair)
        elif prim.IsA(UsdGeom.Mesh):
            UsdShade.MaterialBindingAPI.Apply(prim).Bind(grey)

    # Camera: 35 mm at the distance that frames the bounds, from the front, the side or three quarters above
    yaw = {"front": 0.0, "side": 90.0, "three": 35.0, "back": 180.0}[a.view]
    pitch = -12.0
    fov = 2 * math.atan(18.0 / 35.0)
    dist = radius / math.sin(fov / 2) / a.zoom
    d = Gf.Vec3d(math.sin(math.radians(yaw)) * math.cos(math.radians(pitch)), -math.sin(math.radians(pitch)),
                 math.cos(math.radians(yaw)) * math.cos(math.radians(pitch)))
    cam = UsdGeom.Camera.Define(stage, "/QA/cam")
    cam.CreateFocalLengthAttr(35)
    w, hgt = (int(v) for v in a.res.split("x"))
    cam.CreateHorizontalApertureAttr(36)
    cam.CreateVerticalApertureAttr(36 * hgt / w)
    cam.CreateClippingRangeAttr(Gf.Vec2f(radius * 0.01, dist + radius * 4))
    m = Gf.Matrix4d().SetLookAt(Gf.Vec3d(center) + d * dist, Gf.Vec3d(center), Gf.Vec3d(0, 1, 0)).GetInverse()
    cam.AddTransformOp().Set(m)
    if a.shutter:
        cam.CreateShutterOpenAttr(0.0)
        cam.CreateShutterCloseAttr(a.shutter)

    if not a.no_dome:
        UsdLux.DomeLight.Define(stage, "/QA/dome").CreateIntensityAttr(0.35)
    key = UsdLux.DistantLight.Define(stage, "/QA/key")
    key.CreateIntensityAttr(2.5)
    key.CreateAngleAttr(2.0)
    key.CreateColorAttr(Gf.Vec3f(1.0, 0.93, 0.85))
    key.AddRotateXYZOp().Set(Gf.Vec3f(-45, yaw - 35, 0))
    rim = UsdLux.DistantLight.Define(stage, "/QA/rim")
    rim.CreateIntensityAttr(3.0)
    rim.CreateAngleAttr(2.0)
    rim.CreateColorAttr(Gf.Vec3f(0.8, 0.88, 1.0))
    rim.AddRotateXYZOp().Set(Gf.Vec3f(-20, yaw + 160, 0))

    settings = UsdRender.Settings.Define(stage, "/QA/Render/settings")
    settings.CreateResolutionAttr(Gf.Vec2i(w, hgt))
    settings.CreateCameraRel().SetTargets(["/QA/cam"])
    settings.GetPrim().CreateAttribute("cycles:samples", Sdf.ValueTypeNames.Int).Set(a.samples)
    settings.GetPrim().CreateAttribute("karma:global:pathtracedsamples", Sdf.ValueTypeNames.Int).Set(a.samples)
    product = UsdRender.Product.Define(stage, "/QA/Render/product")
    settings.CreateProductsRel().SetTargets([product.GetPath()])
    var = UsdRender.Var.Define(stage, "/QA/Render/product/color")
    var.CreateDataTypeAttr("color4f")
    var.CreateSourceNameAttr("color")
    var.CreateSourceTypeAttr("raw")
    var.GetPrim().CreateAttribute("driver:parameters:aov:husk:name", Sdf.ValueTypeNames.String).Set("color")
    product.CreateOrderedVarsRel().SetTargets([var.GetPath()])
    stage.SetMetadata("renderSettingsPrimPath", "/QA/Render/settings")
    stage.GetRootLayer().Save()
    print(f"{a.out}: frame {frame}, bounds {rng.GetMin()} {rng.GetMax()}")


if __name__ == "__main__":
    main()
