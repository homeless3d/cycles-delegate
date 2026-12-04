# hython check: subdivision surfaces that move, on their limit surface (see scene.usda). Cycles cannot move the vertices of a
# surface it dices, so a cube that moves (its `points` change by 0.08 over the shutter) is refined on the CPU, here at level 2 (96
# quads). Its vertices are put on the limit surface (OpenSubdiv's limit masks), and with them its normals (split along creases that
# are still sharp). The same cube standing still, diced by Cycles, is the reference: the two are compared pixel by pixel (the
# moving one has a blur of 0.16 units, 1.6 px), the plain cube and the one with every edge creased (sharp), and the whole image with
# Karma 22's in 16 pixel blocks (Karma's alpha reaches about 2 px further at every edge, also on a plain square).
# At level 2 (96 quads), measured: with the limit surface the silhouette is 1388 px against the diced 1420 (inscribed facets) and the
# pixels differ by 0.0036 (sharp cube 0.0019); the refined control points of 1.15.0 gave 1526 px (outside the surface) and 0.0083
# (sharp 0.0160, the creases shaded smooth).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
pixels = img.get_pixels(oiio.FLOAT)
ref = karmaref.Reference(HERE, block=16, mean=0.015, largest=0.12)
ref.check("image", pixels[:, :, :3])
ref.finish()
if ref.recording:
    sys.exit(0)

alpha = pixels[:, :, 3]
for name, cx in (("smooth", 130), ("sharp", 270)):
    top = (slice(50 - 36, 50 + 36), slice(cx - 36, cx + 36))      # y = 5: the moving cube
    bottom = (slice(150 - 36, 150 + 36), slice(cx - 36, cx + 36))  # y = -5: the one that stands still
    a, b = pixels[top][:, :, :3], pixels[bottom][:, :, :3]
    difference = float(np.abs(a - b).mean())
    area_a, area_b = float((alpha[top] > 0.5).sum()), float((alpha[bottom] > 0.5).sum())
    print(f"{name}: moving against still, mean difference {difference:.4f}, silhouette {area_a:.0f} px against {area_b:.0f}")
    assert difference < 0.006, f"{name}: the refined cube differs from the diced one by {difference:.4f}"
    assert abs(area_a - area_b) < 0.04 * area_b, (name, area_a, area_b)
print("M06_motionblur_subd_limit OK")
