# hython check: what a keyframed Transform LOP leaves on the stage is one time sample at the frame being cooked (checked on a LOP network in
# Houdini 21), so a sphere moved that way has nothing to blur from, whichever renderer: Karma 22 sweeps columns 80..111 and the delegate must too (a
# radius of 1 at 16 px per unit). Samples either side of the frame, what the Motion Blur LOP writes, blur it: Karma 22 sweeps 66..125
# (the analytic sweep is 64..128, where the coverage is nearly 0). Viewport or husk make no difference: it is the stage.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant


def columns(img):
    cols = [x for x in range(img.spec().width) if img.getpixel(x, 48)[3] > 0.02]
    return cols[0], cols[-1]


sharp = columns(oiio.ImageBuf(sys.argv[1]))
print("one sample: columns", sharp)
assert abs(sharp[0] - 80) <= 2 and abs(sharp[1] - 111) <= 2, f"one time sample swept columns {sharp}, Karma 22 80..111"
prims = 'over "World"\n{\n    over "ball"\n    {\n        double3 xformOp:translate.timeSamples = {1.5: (-1, 0, 0), 2.5: (1, 0, 0)}\n    }\n}\n'
img, _, _ = variant.render(HERE, "", "two_samples", prims=prims, frame=2)
blurred = columns(img)
print("samples either side of the frame: columns", blurred)
assert abs(blurred[0] - 66) <= 2 and abs(blurred[1] - 125) <= 2, f"samples either side swept columns {blurred}, Karma 22 66..125"
print("M06_motionblur_single_sample OK")
