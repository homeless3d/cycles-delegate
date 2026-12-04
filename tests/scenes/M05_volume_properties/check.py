# hython check: per-object volume properties, seen at 16 px per unit (box.vdb has density 1 for |x|,|y|,|z| < 0.95
# so a ray through the middle crosses 1.9 units; absorption 0.5 * density gives exp(-0.95) = 0.387):
#   x=-4.5 default (linear voxel interpolation)
#   x=-1.5 primvars:karma:object:volumefilter "point" (+ volumesteprate 0.5, volumequality 2): nearest voxel,
#          a sharp box edge. Karma 21 gives 0.368 inside (it counts 2.0 units) and 1.0 right outside
#   x= 1.5 primvars:cycles:object:volume_interpolation_method "cubic" + volume_step_rate 2
#   x= 4.5 a cube of size 2 with primvars:karma:object:volumeuniform and absorption 0.1: exp(-0.2) = 0.819
#          (analytic; Karma 21 gives 0.75 because it uses 4 samples per ray, volumeuniformsamples)
# Karma 22 (22.0.466, measured 2026-11-08) gives the same as Karma 21: 0.413 / 0.368 / 0.368 (uniform 0.75); the values
# in the checks are Karma 21's and the analytic expectations.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
px = lambda x, y=32: img.getpixel(x, y)[0]


def near(name, got, want, tol):
    assert abs(got - want) <= tol * want, f"{name}: got {got:.4f}, expected {want:.4f}"


assert abs(px(2) - 1.0) < 0.01 and abs(px(100, 2) - 1.0) < 0.01, "backdrop"
inside = math.exp(-0.95)
near("linear centre", px(24), inside, 0.03)
# linear box edge: the density ramps from 1 at the voxel centre 0.9 to 0 at 1.0, so the edge pixels are symmetric about the box
# centre (pixel 24: 8 and 39 are the 0.76 pixels) and the pixel outside (40) is clear. Karma 22 shows the box about one voxel
# wider on both sides (0.68 at pixel 40, clear at 41, also symmetric); this check used to expect Karma's 0.84 at pixel 40, which
# Cycles only reached because its VDB texture was half a voxel off (field.cpp, shiftHalfVoxel).
assert abs(px(8) - px(39)) < 0.06 and 0.65 < px(8) < 0.86, f"linear box edge pixels {px(8):.3f} / {px(39):.3f}"
assert px(40) > 0.9 and px(7) > 0.9, f"pixels outside the linear box: {px(7):.3f} / {px(40):.3f}"
near("point centre", px(72), inside, 0.03)
# point filter: the voxels end at +-0.95 (a sharp edge at pixel 87.2); Karma counts 2.0 units (edge at 88)
near("point last pixel inside", px(85), inside, 0.07)
assert 0.8 < px(87) < 0.95, f"point filter edge pixel {px(87):.3f}"
assert px(88) > 0.99, f"point filter must give a sharp edge, pixel outside the box is {px(88):.3f}"
near("cubic centre", px(120), inside, 0.03)
# cubic interpolation is softer than linear: the density spills one voxel past the box (0.94 at pixel 136 where linear is
# clear) and the edge pixel is darker (0.71 against 0.755). This used to flip between runs: the three volumes share one
# material, and each wrote its interpolation to that one shader, so the last to sync decided for all three
assert 0.68 < px(135) < 0.74 and abs(px(135) - px(104)) < 0.03, f"cubic box edge pixels {px(104):.3f} / {px(135):.3f}"
assert 0.9 < px(136) < 0.97, f"pixel just outside the cubic box {px(136):.3f}"
assert 0.9 < px(103) < 0.97 and px(137) > 0.99 and px(102) > 0.99, f"cubic spill is one voxel: {px(102):.3f} {px(103):.3f} / {px(137):.3f}"
assert px(40) > 0.99, "the linear box must not take the cubic spill"
near("uniform cube", px(168), math.exp(-0.2), 0.03)
print("M05_volume_properties OK")
