# hython check: time samples that are all the same are no motion (see scene.usda). The render statistics husk writes into the
# EXR header count the geometry that carries motion steps and the objects with motion transforms: the stretcher alone deforms,
# the slider alone moves by its transform; the still quad has neither (it used to get identical motion steps). The
# image: the still quad is sharp, the slider and the stretcher are blurred (16 px per unit, x = 0 at px 96).
import sys
import OpenImageIO as oiio

exr = sys.argv[1]
img = oiio.ImageBuf(exr)
meta = {a.name: a.value for a in oiio.ImageInput.open(exr).spec().extra_attribs}
assert meta.get("motionGeometry") == 1, f"geometry with motion steps: {meta.get('motionGeometry')}, expected 1 (the stretcher)"
assert meta.get("motionObjects") == 1, f"objects with motion transforms: {meta.get('motionObjects')}, expected 1 (the slider)"
# The stretcher's samples at frames 1, 2, 3 give three motion steps (open, frame, close: Cycles goes linearly between them as the
# samples do), its 4 vertices stored twice more; it used to get five (16 more vertices). The slider's transform takes five
# (rotations are interpolated between steps, not linearly)
assert meta.get("motionVertexSteps") == 8, f"vertex positions of the steps other than the frame's: {meta.get('motionVertexSteps')}"
assert meta.get("motionStepsMax") == 5, meta.get("motionStepsMax")


def alpha(x):
    return img.getpixel(int(96 + x * 16), 48)[3]


# still: x -5 .. -3, sharp
for x in (-4.9, -4, -3.1):
    assert alpha(x) > 0.97, f"still quad at x={x}: alpha {alpha(x):.3f}"
for x in (-5.2, -2.8):
    assert alpha(x) < 0.03, f"still quad edge at x={x}: alpha {alpha(x):.3f}"
# slider: right edge 0 -> 1 over the shutter, covered at x = 0.75 a quarter of it
assert abs(alpha(0.75) - 0.25) < 0.08, f"slider at x=0.75: alpha {alpha(0.75):.3f}, expected 0.25"
# stretcher: right edge 3.5 -> 4 -> 4.75, beyond x = 4.25 a third of the shutter
assert abs(alpha(4.25) - 1 / 3) < 0.08, f"stretcher at x=4.25: alpha {alpha(4.25):.3f}, expected 0.33"
print("M06_motionblur_static_samples OK")
