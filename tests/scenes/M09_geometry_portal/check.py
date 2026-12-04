# hython check: Karma's Is Portal on a mesh (primvars:karma:object:isportal, alias primvars:cycles:object:isportal). Karma 22 (256 spp):
# the quad renders as M03_portal_block's Portal Light of the same size (centre of the floor 0.195, Portal Light 0.201; corner 0.002; behind
# the portal 0.000; mean 0.031), whichever way the quad is wound, and the quad itself is not seen. The delegate makes each planar rectangle a
# Cycles portal on both sides (core patch 0008 blocks the dome elsewhere): the floor under it sees the dome through a square of half-width
# 1.5 at height 3, form factor 0.239 (Karma's 256 samples are noisier). A quad that is not a rectangle has no Cycles equivalent (warning).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant
from m9props import over_prim


def measure(a):
    return a[30:34, 30:34, 0].mean(), a[:8, :8, 0].mean(), a[24:40, 48:56, 0].mean(), a[..., 0].mean()


def check(name, values):
    centre, corner, behind, mean = values
    print(f"{name}: centre {centre:.3f} corner {corner:.3f} behind {behind:.3f} mean {mean:.3f}")
    assert abs(centre - 0.239) < 0.015, f"{name}: under the portal {centre}"
    assert corner < 0.01, f"{name}: away from the portal the floor gets next to nothing ({corner})"
    assert behind < 0.01, f"{name}: behind the portal there is no dome light ({behind})"
    assert abs(mean - 0.031) < 0.008, f"{name}: mean {mean}"


check("scene", measure(oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)))
flipped = over_prim("portal", "        point3f[] points = [(-1.5, 3, 1.5), (1.5, 3, 1.5), (1.5, 3, -1.5), (-1.5, 3, -1.5)]")
img, _, _ = variant.render(HERE, "", "flipped", prims=flipped, meta="metersPerUnit = 1")
check("wound the other way", measure(img.get_pixels(oiio.FLOAT)))
plain, _, log = variant.render(HERE, "", "not_portal", prims=over_prim("portal", '        bool primvars:karma:object:isportal = 0 (interpolation = "constant")'),
                               meta="metersPerUnit = 1")
a = plain.get_pixels(oiio.FLOAT)
assert a[:8, :8, 0].mean() > 0.9, "without the flag the dome lights the whole floor"
print("M09_geometry_portal OK")
