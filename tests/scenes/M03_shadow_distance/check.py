# hython check: shadow:distance (core patch 0004) against Karma 22, on a floor with two blockers. A distance of 3 keeps the shadow of the blocker a
# shadow ray reaches after 1.41 and drops that of the one it reaches after 5.66; without it both cast one.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import karmaref
import variant

ref = karmaref.Reference(HERE, block=8)
with_limit = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)[..., :3]
ref.check("distance", with_limit)
none, _, _ = variant.render(HERE, "", "none", renderer=ref.renderer, meta="metersPerUnit = 1", prims="""
over "World"
{
    over "light"
    {
        float inputs:shadow:distance = -1
    }
}
""")
pixels = none.get_pixels(oiio.FLOAT)[..., :3]
ref.check("none", pixels)
print("largest change from the distance:", abs(with_limit - pixels).max())
assert ref.recording or abs(with_limit - pixels).max() > 0.1, "the distance must change the image"
ref.finish()
print("M03_shadow_distance OK")
