# hython check: Karma's per-object "Enable Motion Blur" (primvars:karma:object:mblur, or primvars:cycles:object:mblur). One object per row, all
# moving over a shutter of one frame centred on frame 2 (orthographic, 16 px per unit): with the switch off an object keeps its frame-2 position
# and stays sharp while the rows around it blur. It applies to transforms, `points` samples, velocity blur and Points alike. The columns each
# row sweeps (alpha > 0.02) are what Karma 22 sweeps; alpha is saturated to 1 there, so the profile is checked against the stage for the first rows.
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import motion_common
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 288)

# Karma 22. x_off_cycles is Cycles' own name, which Karma does not read (it blurs 40..103), so the columns are those of x_off.
motion_common.check_rows("M06_motionblur_object", img, 8.0, {
    "x_on": (41, 103), "x_off": (87, 105), "x_off_cycles": (87, 105),
    "d_on": (15, 156), "d_off": (15, 160),
    "v_on": (65, 127), "v_off": (87, 104),
    "p_on": (43, 100), "p_off": (90, 101),
})

# The blurred square: its centre goes -3 -> 0 -> -3 over the shutter (it is 1 wide, x = -3.5 .. 0.5), the sharp one sits at x = 0
def path(t):
    return -3.0 + 3.0 * (1.0 - abs(t - 2.0) / 0.5)

cover = motion_common.shutter_coverage(path, 0.5)
for px in (60, 70, 80, 90, 100):
    x = (px + 0.5 - 96) / 16
    row = int(round(144 - 16 * 8.0))
    got = img.getpixel(px, row)[3]
    assert abs(got - cover(x)) <= 0.06, f"x_on: coverage at x={x:.2f} is {got:.3f}, expected {cover(x):.3f}"
for label, y in (("x_off", 6.9), ("x_off_cycles", 5.8)):
    row = int(round(144 - 16 * y))
    for px, want in ((96, 1.0), (90, 1.0), (101, 1.0), (82, 0.0), (110, 0.0)):
        got = img.getpixel(px, row)[3]
        assert abs(got - want) <= 0.05, f"{label}: alpha at column {px} is {got:.3f}, a sharp square has {want}"

# A volume's velocity blur stops with the switch too (Karma 22 renders that scene's volumes opaque, so there is no reference): the box of
# M05_vdb_velocity that sweeps +-1 unit with vblur = 1 stays sharp, as the one without vblur does
prims = 'over "World"\n{\n    over "blur"\n    {\n        bool primvars:cycles:object:mblur = 0 (interpolation = "constant")\n    }\n}\n'
vol, _, _ = variant.render(os.path.normpath(os.path.join(HERE, "..", "M05_vdb_velocity")), "", "mblur_off", prims=prims, frame=2)
inside = math.exp(-3 * 0.9)
px = lambda x, y=16: vol.getpixel(x, y)[0]
for x in range(62, 67):
    assert abs(px(x) - inside) < 0.02, f"volume with Enable Motion Blur off: pixel {x} is {px(x):.3f}, a sharp box has {inside:.3f}"
assert px(53) > 0.98 and px(75) > 0.98, "volume with Enable Motion Blur off still blurs"
print("M06_motionblur_object OK")
