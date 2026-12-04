# hython check: true displacement of a subdivision surface that moves (see scene.usda). The plane with a plateau texture, seen almost
# edge-on, slides 1.5 units over the frames 1 to 3 (the shutter of one frame covers 0.75 either side of the middle). On the left it moves
# by `points`, so it is refined on the CPU (denser, up to level 5, because true displacement pushes the vertices that exist: Cycles
# cannot dice a surface that moves), on the right by a transform and Cycles dices it. The two must give the same picture (alpha within
# 0.008 on average over the 64 columns around each plane; 0.003 measured, 0.017 with 1.15.0's level 3 of refined control points), the
# plateau must lift the blurred band by about 8 px (0.5 units along the normal), and the alpha must be Karma 22's in 8 pixel blocks
# (0.0009 on average, 0.014 at most, measured).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
pixels = img.get_pixels(oiio.FLOAT)
ref = karmaref.Reference(HERE, block=8, mean=0.01, largest=0.1)
ref.check("alpha", pixels[:, :, 3:4])
ref.finish()
if ref.recording:
    sys.exit(0)

alpha = pixels[:, :, 3]
left, right = alpha[:, 40 - 32:40 + 32], alpha[:, 152 - 32:152 + 32]
difference = float(np.abs(left - right).mean())
print(f"refined against diced: alpha differs by {difference:.4f} on average")
assert difference < 0.008, difference


def reach(a):
    """First row (from the top) with any alpha above 0.05, per column."""
    return np.array([np.nonzero(a[:, x] > 0.05)[0][0] if (a[:, x] > 0.05).any() else 99 for x in range(a.shape[1])])


r = reach(left)
middle, outside = int(r[28:36].min()), int(np.median(r[4:10]))
print(f"refined plane: band reaches row {middle} over the plateau, {outside} beside it")
assert 6 <= outside - middle <= 10, (middle, outside)
print("M06_motionblur_subd_displace OK")
