# hython check: deformation blur of ribbons and curves (see scene.usda for the five columns). Analytic where the swept shape is
# known: the sliding flat and oriented ribbons (half width 0.25, centre x - 0.5 to x + 0.5 over the shutter), the oriented ribbon
# whose normals turn (u = 0.25 to 0.75 of the way from the camera to +x: apparent width from 0.95 to 0.32) and the curve whose
# `widths` have time samples, which Karma 22 does not blur (it keeps the width of the frame, 0.5: measured on round and ribbon,
# linear and cubic, constant and vertex widths). Every column also sweeps the columns Karma 22 sweeps.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import curveblur

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (320, 96)

worst = 0.0
for row in (40, 48, 56):
    worst = max(worst, curveblur.check_profile("flat", img, row, range(0, 64), lambda t: -8.5 + t, lambda t: 0.25, 0.06))
    worst = max(worst, curveblur.check_profile("oriented", img, row, range(64, 128), lambda t: -4.5 + t, lambda t: 0.25, 0.06))
    worst = max(worst, curveblur.check_profile("turning", img, row, range(192, 256), lambda t: 4.0,
                                               curveblur.turning_half(1.0, 0.25, 0.75), 0.08))
    # the width of the frame, sharp: Karma ignores the time samples of widths
    for px in range(284, 292):
        assert img.getpixel(px, row)[3] > 0.95, f"growing: alpha at x={curveblur.x_of(px):.2f} is {img.getpixel(px, row)[3]:.3f}"
    for px in (281, 282, 293, 294):
        assert img.getpixel(px, row)[3] < 0.05, f"growing: alpha at x={curveblur.x_of(px):.2f} is {img.getpixel(px, row)[3]:.3f}"
print(f"analytic columns within {worst:.3f}")

# Karma 22, 256 path-traced samples: first and last column with alpha > 0.5, per column of the scene
curveblur.check_extents("M06_motionblur_ribbons", img, {
    24: [(20, 44), (84, 108), (153, 166), (215, 232), (283, 291)],
    40: [(19, 43), (83, 107), (149, 170), (215, 232), (284, 291)],
    48: [(20, 44), (84, 107), (148, 171), (215, 232), (284, 291)],
    56: [(19, 43), (84, 108), (150, 169), (215, 232), (284, 291)],
    72: [(20, 44), (83, 108), (154, 165), (215, 232), (284, 292)],
})

log = os.path.join(os.path.dirname(sys.argv[1]), "husk.log")
assert "change topology" not in open(log).read(), "a ribbon lost its deformation blur (see husk.log)"
curveblur.check_gpu("M06_motionblur_ribbons", HERE, sys.argv[1], 2)
print("M06_motionblur_ribbons OK")
