# hython check: a million instances sync and tear down in seconds. The delegate deleted the Cycles objects of an instanced prim
# one at a time, and Cycles looks each deleted node up in its list of objects: the teardown of a million instances took about a
# minute after the image was written. They are now deleted in one go. check.py renders the
# scene again and times the whole husk run (stage, sync, a 48 x 32 image of one sample, teardown).
import os
import sys
import time
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import variant

path = sys.argv[1]
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
assert meta.get("cycles:geometry:objects") == 1000000, meta.get("cycles:geometry:objects")
image = oiio.ImageBuf(path)
covered = sum(image.getpixel(x, y)[3] > 0 for x in range(48) for y in range(32))
assert covered > 100, f"{covered} pixels covered by the instances"

start = time.time()
variant.render(os.path.dirname(os.path.abspath(__file__)), tag="timed")
elapsed = time.time() - start
# Measured at nice 19 on a 12 thread machine busy with other work: 14 s now, 75 s before
assert elapsed < 40, f"husk took {elapsed:.0f} s for a million instances"
print(f"M09_instances_million OK ({elapsed:.1f} s)")
