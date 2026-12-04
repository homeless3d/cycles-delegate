# hython check: a 32 x 32 grid with a red subset (left half) and a green one (right half) of 512 faces each, ambient 0.5,
# 32 px/unit: red / green diffuse -> 0.5 in that channel only. Run it with tests/run_fenced.sh too: the subsets' index
# arrays are large enough for the guard-page allocator to catch a read of a destroyed mesh topology (husk 22).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 64)

def dominant(x, channel, name):
    px = img.getpixel(int(64 + x * 32), 32)[:3]
    others = [v for i, v in enumerate(px) if i != channel]
    assert abs(px[channel] - 0.5) < 0.06 and max(others) < 0.05, f"{name}: {px}"

dominant(-1.0, 0, "left (red)")
dominant(-0.25, 0, "left near the middle (red)")
dominant(0.25, 1, "right near the middle (green)")
dominant(1.0, 1, "right (green)")
print("M04_geom_subsets_large OK")
