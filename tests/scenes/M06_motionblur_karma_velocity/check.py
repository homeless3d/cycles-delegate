# hython check: velocity and acceleration blur as Karma 22 makes them (see scene.usda), row by row against Karma's coverage
# profiles; then Cycles' own way (cycles:motion_blur_karma off): the points samples win over the velocities and the
# accelerations follow their parabola.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import blurrows
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
if not blurrows.check_karma(HERE, img, {4: "samples_and_velocity", 2: "accel_2", 0: "accel_3", -2: "accel_5", -4: "point_accel"}):
    own, _, _ = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2)
    rows = blurrows.profiles(own)
    # the samples: x -4 .. 4 over the shutter (frames 1.5 .. 2.5 of -8 .. 8), not the velocities' 1 .. -1 (px 170 .. 229)
    lo, hi = blurrows.extent(rows[4])
    assert abs(lo - 114) <= 2 and abs(hi - 285) <= 2, f"Cycles' way: samples and velocity sweep {lo}..{hi}, the samples 114..285"
    # the parabola x = t + 1.5 t^2 reaches -1/6 (px 187), Karma's straight segment only 0.5 (px 200)
    lo, hi = blurrows.extent(rows[2])
    assert abs(lo - 187) <= 2 and abs(hi - 255) <= 2, f"Cycles' way: the acceleration sweeps {lo}..{hi}, its parabola 187..255"
print("M06_motionblur_karma_velocity OK")
