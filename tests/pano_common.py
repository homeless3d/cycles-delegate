# Shared by the M06 panoramic-lens checks (run with hython): predicts, from the stage itself, where
# each small sphere must appear for the camera's lens, and compares with the rendered alpha.
#
# Lenses (Karma's kma_physicallens `lens_projection`, measured against Karma; angles from the camera
# axis -Z, f = focalLength / horizontalAperture, W the image width in pixels):
#   polar              latitude-longitude, 360 x 180 degrees, the camera direction at the left edge
#   cylindrical        Karma 22: longitude grows to the right with the camera direction a quarter of
#                      the width in, y = 5 W tan(latitude) pixels (independent of focal length and
#                      apertures, so spheres are stretched into tall strips). Karma 21 mirrored it and
#                      spanned tan(latitude) = -1..1 over the height; Cycles follows Karma 22.
#   polar_equidistant  r = f W theta        polar_equisolid  r = 2 f W sin(theta / 2)
#   polar_stereographic r = 2 f W tan(theta / 2)
# and Cycles' own mirrorball (cycles:camera:panorama_type) for which the formula is Cycles'.
import math
import sys
import OpenImageIO as oiio
from pxr import Usd, UsdGeom, UsdShade, UsdRender


def _project(lens, d, f, w, h):
    """Pixel position (x, y, continuous, y down) of the unit direction `d` (camera space)."""
    x, y, z = d
    if lens in ("polar", "cylindrical"):
        lon = math.atan2(x, -z) % (2 * math.pi)
        if lens == "polar":
            return lon / (2 * math.pi) * w, h / 2 - math.asin(y) / math.pi * h
        lat = math.asin(y)
        return (0.25 + lon / (2 * math.pi)) * w % w, h / 2 - 5.0 * w * math.tan(lat)
    if lens == "mirrorball":
        # Cycles' mirrorball looks along +y of its own space (our -Z) and the centre pixel sees
        # what is behind the camera; its x is our X and its z our Y
        px, py, pz = x, -z, y
        py -= 1.0
        div = 2.0 * math.sqrt(max(-0.5 * py, 0.0))
        px, pz = px / div, pz / div
        return 0.5 * (px + 1) * w, h - 0.5 * (pz + 1) * h
    theta = math.acos(-z)
    r = {"polar_equidistant": theta,
         "polar_equisolid": 2 * math.sin(theta / 2),
         "polar_stereographic": 2 * math.tan(theta / 2)}[lens] * f * w
    n = math.hypot(x, y) or 1.0
    return w / 2 + r * x / n, h / 2 - r * y / n


def expected_spheres(scene):
    stage = Usd.Stage.Open(scene)
    settings = UsdRender.Settings(stage.GetPrimAtPath(stage.GetMetadata("renderSettingsPrimPath")))
    w, h = settings.GetResolutionAttr().Get()
    cam = UsdGeom.Camera(stage.GetPrimAtPath(settings.GetCameraRel().GetTargets()[0]))
    f = cam.GetFocalLengthAttr().Get() / cam.GetHorizontalApertureAttr().Get()
    lens = settings.GetPrim().GetAttribute("cycles:camera:panorama_type").Get()
    if lens is None:
        shader = next(p for p in stage.Traverse() if p.GetAttribute("inputs:lens_projection"))
        lens = shader.GetAttribute("inputs:lens_projection").Get()
    spheres = []
    for prim in stage.Traverse():
        if prim.GetTypeName() == "Sphere":
            t = prim.GetAttribute("xformOp:translate").Get()
            n = math.sqrt(sum(c * c for c in t))
            # a cylindrical lens stretches a sphere of angular radius r/n vertically by 5 W
            tall = 5 * w * prim.GetAttribute("radius").Get() / n if lens == "cylindrical" else 0
            spheres.append((prim.GetName(), _project(lens, [c / n for c in t], f, w, h), tall))
    return lens, int(w), int(h), spheres


def check(name, scene, exr, tolerance=1.0, window=7):
    lens, w, h, spheres = expected_spheres(scene)
    img = oiio.ImageBuf(exr)
    assert (img.spec().width, img.spec().height) == (w, h), "size"
    alpha = [[img.getpixel(x, y)[3] for x in range(w)] for y in range(h)]
    covered = set()
    for sphere, (ex, ey), tall in spheres:
        sx = sy = mass = 0.0
        for dy in range(-window - int(tall) - 2, window + int(tall) + 3):
            for dx in range(-window, window + 1):
                px, py = int(math.floor(ex)) + dx, int(math.floor(ey)) + dy
                if not 0 <= py < h:
                    continue
                px %= w  # the seam of the 360 degree lenses
                a = alpha[py][px]
                covered.add((px, py))
                if a > 0:
                    # position relative to the expected one, so a sphere across the seam works
                    sx += a * (int(math.floor(ex)) + dx + 0.5 - ex)
                    sy += a * (py + 0.5 - ey)
                    mass += a
        assert mass > 1.5, f"{name}/{sphere}: nothing near ({ex:.1f}, {ey:.1f})"
        assert abs(sx / mass) <= tolerance and abs(sy / mass) <= tolerance, \
            f"{name}/{sphere}: expected ({ex:.2f}, {ey:.2f}), off by ({sx / mass:+.2f}, {sy / mass:+.2f}) px"
    # (outside the ball of a mirrorball Cycles leaves alpha 1)
    outside = lambda x, y: lens == "mirrorball" and math.hypot(x + .5 - w / 2, y + .5 - h / 2) > w / 2 - 1
    stray = [(x, y) for y in range(h) for x in range(w)
             if alpha[y][x] > 0.05 and (x, y) not in covered and not outside(x, y)]
    assert not stray, f"{name}: coverage away from every sphere, e.g. at {stray[:3]}"
    print(f"{name} OK ({lens}, {len(spheres)} spheres within {tolerance} px)")


def main(name):
    check(name, sys.argv[0].replace("check.py", "scene.usda"), sys.argv[1])
