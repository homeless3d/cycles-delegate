# hython check: a portal stops the dome light entering anywhere but through it (core patch 0008), as in Karma, whose 256 samples here are far noisier: its image
# averages 0.032 where this one averages 0.031. Under the portal the floor sees the dome through a square of half-width 1.5 at height 3, form factor (Nusselt) 0.239.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import numpy as np

a = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)[..., 0]
centre = a[30:34, 30:34].mean()
assert abs(centre - 0.239) < 0.01, centre
assert a[:8, :8].mean() < 0.01, "away from the portal the floor gets next to nothing"
assert abs(a.mean() - 0.032) < 0.008, a.mean()
print("mean", a.mean(), "centre", centre, "above the portal", a[24:40, 48:56].mean())
assert a[24:40, 48:56].mean() < 0.01, "behind the portal there is no dome light"
print("M03_portal_block OK")
