# hython check: ribbons whose shape changes over the shutter (see scene.usda). Analytic: "both" (centre x - 1 to x + 1, normals
# u = 0.25 to 0.75 of the way from the camera to +x, width 1), the velocity-blurred ribbon (1 unit per frame: x - 0.5 to x + 0.5)
# and both copies of the instanced ribbon (the same slide); the static bend stays sharp. The zigzag, whose bends turn the other
# way during the shutter, must keep its blur (one mesh topology at every motion step) and sweep what Karma 22 sweeps.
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
    worst = max(worst, curveblur.check_profile("both", img, row, range(64, 128), lambda t: -5.0 + 2 * t,
                                               curveblur.turning_half(1.0, 0.25, 0.75), 0.08))
    worst = max(worst, curveblur.check_profile("velocity", img, row, range(128, 192), lambda t: -0.5 + t, lambda t: 0.25, 0.06))
for row in (28, 32, 36, 60, 64, 68):
    worst = max(worst, curveblur.check_profile("instanced", img, row, range(192, 256), lambda t: 3.5 + t, lambda t: 0.25, 0.06))
print(f"analytic columns within {worst:.3f}")
for px, row in ((272, 48), (280, 24), (280, 72)):  # on the static bend: sharp
    assert img.getpixel(px, row)[3] > 0.95, f"static: alpha at ({px}, {row}) is {img.getpixel(px, row)[3]:.3f}"

# Karma 22, 256 path-traced samples: first and last column with alpha > 0.5, per column of the scene
curveblur.check_extents("M06_motionblur_ribbon_shapes", img, {
    24: [(24, 39), (72, 114), (148, 172), (211, 235), (278, 289)],
    40: [(24, 38), (73, 114), (148, 171), (212, 235), (270, 281)],
    48: [(17, 47), (72, 113), (147, 171), None, (267, 278)],
    56: [(24, 39), (72, 114), (148, 172), (211, 235), (270, 282)],
    72: [(24, 39), (72, 114), (147, 171), (212, 235), (278, 289)],
})

log = os.path.join(os.path.dirname(sys.argv[1]), "husk.log")
assert "change topology" not in open(log).read(), "a ribbon lost its deformation blur (see husk.log)"
curveblur.check_gpu("M06_motionblur_ribbon_shapes", HERE, sys.argv[1], 2)
print("M06_motionblur_ribbon_shapes OK")
