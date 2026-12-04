# hython check: bounce limits per object (core patch 0010, karma:object:diffuselimit and friends), against Karma for the diffuse one (recorded from Karma 21: hython 22 was crashing; same semantics expected, not compared).
# The right floor must be unchanged and the left must lose its indirect light.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import karmaref

ref = karmaref.Reference(HERE, block=8, mean=0.03, largest=0.2)
a = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)[..., :3]
ref.check("limit", a)
if not ref.recording:
    left, right = a[8:18, 8:24].mean(), a[8:18, 40:56].mean()
    print("on the side of the wall the sun lights, left", left, "right", right)
    assert left < right - 0.03, "the indirect light of the left floor must be gone"
ref.finish()
print("M08_object_limits OK")
