# hython check: the ridge of a displaced subdivision surface that the delegate refines on the CPU ("none" boundary). The
# face covers columns 8..248; the far edge of the flat face is the top of its band, and the ridge (around column 124) rises
# 0.3 cos 10 units = 35 px above it.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
w, h = img.spec().width, img.spec().height
assert (w, h) == (256, 96)


def top(x):
    for y in range(h):
        if img.getpixel(x, y)[3] > 0.5:
            return y
    return h


flat = sorted(top(x) for x in list(range(40, 100)) + list(range(150, 220)))
edge = flat[len(flat) // 2]
assert edge < h, "the face is there"
ridge = min(top(x) for x in range(112, 137))
lift = edge - ridge
print("far edge row", edge, "ridge row", ridge, "lift", lift)
assert flat[-1] - flat[0] <= 2, ("the face is flat away from the ridge", flat[0], flat[-1])
assert 20 <= lift <= 45, f"the ridge rises {lift} px above the face, expected about 35"
print("M04_displacement_refined OK")
