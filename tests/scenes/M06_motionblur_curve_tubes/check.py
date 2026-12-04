# hython check: deformation blur of round cubic curves (see scene.usda). "slide" is analytic (half width 0.25, centre x - 0.5 to
# x + 0.5 over the shutter); "wave" keeps its area on every row (a width of 0.5, as the curve stays close to vertical) and both
# sweep the columns Karma 22 sweeps. M09_curve_motionblur covers linear curves.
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
    worst = max(worst, curveblur.check_profile("slide", img, row, range(64, 128), lambda t: -4.5 + t, lambda t: 0.25, 0.06))
print(f"slide within {worst:.3f}")
for row in (24, 32, 40, 48, 56, 64, 72):
    area = sum(img.getpixel(px, row)[3] for px in range(0, 64)) / 16
    assert abs(area - 0.5) <= 0.04, f"wave: row {row} covers {area:.3f} units, expected 0.5"

# Karma 22, 256 path-traced samples: first and last column with alpha > 0.5, per column of the scene (the last three are empty)
curveblur.check_extents("M06_motionblur_curve_tubes", img, {
    24: [(24, 39), (84, 108), None, None, None],
    40: [(24, 39), (83, 107), None, None, None],
    48: [(26, 37), (84, 107), None, None, None],
    56: [(24, 39), (84, 108), None, None, None],
    72: [(24, 38), (83, 108), None, None, None],
})
# Away from the ends of the curves (y = -2 and 2: rows 16 and 80), which differ between the devices without motion as well: CUDA's
# cubic tubes go about 3 px past their end at y = -2, Embree's do not
curveblur.check_gpu("M06_motionblur_curve_tubes", HERE, sys.argv[1], 2, rows=(24, 72))
print("M06_motionblur_curve_tubes OK")
