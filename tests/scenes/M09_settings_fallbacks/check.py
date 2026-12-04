# hython check: Karma's default geometry settings for motion blur and curves (scene.usda), each as a variant of the RenderSettings
# prim, against Karma 22 (22.0.466, 32 samples). Per variant: the columns each square sweeps (alpha > 0.02; a sharp square covers
# 16 to 18, a blurred one 54 to 62, Karma's faint ends shorter) and the curve's alpha at control point P1 (48, 93), which only a
# linear curve reaches, and at the B-spline's point there (48, 86).
#   base:            moving blurred, velocity sharp (no vblur), own blurred, curve B-spline
#   mblur 0:         moving sharp, and own sharp too: the settings' 0 switches motion blur off for every object, its own 1 as well
#   vblur "Velocity Blur": velocity blurred
#   xformsamples 1:  no change (samplesfromstage, on by default, takes the stage's samples)
#   curve_basis 1:   the curve is linear
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant

# variant: (settings lines, moving blurred, velocity blurred, own blurred, linear curve)
VARIANTS = {"base": ("", True, False, True, False),
            "mblur_0": ("bool karma:object:mblur = 0", False, False, False, False),
            "vblur": ('token karma:object:vblur = "Velocity Blur"', True, True, True, False),
            "xformsamples_1": ("int karma:object:xformsamples = 1", True, False, True, False),
            "curve_linear": ("int karma:object:curve_basis = 1", True, False, True, True)}


def blurred(img, row):
    n = sum(1 for px in range(192) if img.getpixel(px, row)[3] > 0.02)
    assert n <= 20 or n >= 40, f"row {row}: {n} columns, neither sharp nor blurred"
    return n >= 40


for tag, (lines, moving, velocity, own, linear) in VARIANTS.items():
    img = oiio.ImageBuf(sys.argv[1]) if tag == "base" else variant.render(HERE, lines, tag, frame=2)[0]
    got = (blurred(img, 16), blurred(img, 48), blurred(img, 112))
    p1, knot = img.getpixel(48, 93)[3], img.getpixel(48, 86)[3]
    assert got == (moving, velocity, own), f"{tag}: blurred (moving, velocity, own) {got}, Karma {(moving, velocity, own)}"
    assert (p1 > 0.5 and knot < 0.1) if linear else (p1 < 0.1 and knot > 0.5), f"{tag}: curve alpha {p1:.2f} at P1, {knot:.2f} at the knot"
    print(f"{tag}: blurred {got}, curve {'linear' if linear else 'B-spline'}")
print("M09_settings_fallbacks OK")
