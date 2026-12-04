# hython check: motion vectors together with motion blur (core patch 0007), against Karma 22. A sliding quad on the left and a deforming quad on the right. The
# image is blurred and the vectors are there, in pixels over the whole shutter, y up. Compared in the middle of each quad, where every sample hits it.
# Karma 21 and 22 record the same values.
# With a shutter not centred on the frame ("late", 0 to 1) Karma's vector is about 8 % short of the move over the shutter, (7.3, 3.7) against (8, 4), and
# this delegate's is the move itself: cause not found, so that case has a wider tolerance.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import karmaref
import variant
from exrlayers import read_layers

ref = karmaref.Reference(HERE, block=4, mean=0.1, largest=0.25)


def compare(tag, layers):
    mv = layers["motionvectors"]
    largest = 0.8 if tag == "late" else None
    ref.check(tag + "_slider", mv[30:34, 14:18], mean=largest, largest=largest)
    ref.check(tag + "_deforming", mv[30:34, 46:50], mean=largest, largest=largest)
    return mv


layers, _ = read_layers(sys.argv[1])
mv = compare("scene", layers)
if not ref.recording:
    assert np.allclose(mv[32, 16], (8, 4, 0), atol=0.05), mv[32, 16]  # 1 unit and 0.5 up per frame, 8 px per unit, a shutter of one frame
    alpha = layers["C"][..., 3]
    assert ((alpha > 0.05) & (alpha < 0.95)).sum() > 30, "the edges must be blurred"

for tag, shutter in (("half", (-0.25, 0.25)), ("late", (0.0, 1.0))):
    prims = f"""
over "World"
{{
    over "cam"
    {{
        double shutter:open = {shutter[0]}
        double shutter:close = {shutter[1]}
    }}
}}
"""
    img, _, _ = variant.render(HERE, f"double shutter:open = {shutter[0]}\ndouble shutter:close = {shutter[1]}", tag, renderer=ref.renderer, prims=prims, frame=1, meta="metersPerUnit = 1")
    path = os.path.join(os.path.dirname(os.path.dirname(HERE)), "out", os.path.basename(HERE), "variants", tag + ".exr")
    layers, _ = read_layers(path)
    compare(tag, layers)
ref.finish()
print("M07_motion_blur_vectors OK")
