# hython check: displacement per OBJECT. The left and the middle plane share one material (true displacement); the middle one
# has primvars:cycles:object:displacement_method = "bump", so it stays flat while the left one is lifted (was: the last
# request won for both). Same checks as M04_displacement. For each plane the check finds the top edge
# of its band in three columns (outside the plateau left and right, and in the middle).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)


def top(x):
    for y in range(64):
        if img.getpixel(int(x), y)[3] > 0.5:
            return y
    return None


def edges(cx):
    # plane centre at pixel 96 + 16 cx; the plateau covers the middle half (+-1 unit = 16 px)
    c = 96 + 16 * cx
    return top(c - 28), top(c), top(c + 28)


left, middle, right = edges(-4)
assert None not in (left, middle, right), (left, middle, right)
assert abs(left - right) <= 1, ("outside the plateau both sides are flat", left, right)
lift = left - middle
assert 5.5 <= lift <= 10.5, f"true displacement lifts the middle by {lift} px, expected 7.9"

left, middle, right = edges(0)
assert abs(left - middle) <= 1 and abs(right - middle) <= 1, ("bump leaves the silhouette flat", left, middle, right)

left, middle, right = edges(4)
lift = left - middle
assert 5.5 <= lift <= 10.5, f"fine dicing: the middle is lifted by {lift} px, expected 7.9"
print("M04_displacement_shared OK")
