# hython check: Generated coordinates (the default Vector of native texture nodes) on a plain 3 x 3 grid and on a Catmull-Clark
# one, 1.8 units wide at 16 px per unit. The gradient texture shows the Generated x: 0 at the left edge, 1 at the right. The
# subdivision surface's boundary is smoothed (the grid shrinks a little), so the values are read between the alpha edges of
# each object: increasing, and 0.5 +- 0.08 in the middle. Before, subdivision surfaces had no Generated attribute (all 0).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 64)
for name, lo, hi in (("plain", 0, 64), ("subd", 64, 128)):
    covered = [x for x in range(lo, hi) if img.getpixel(x, 32)[3] > 0.9]
    left, right = covered[0], covered[-1]
    values = [img.getpixel(int(left + f * (right - left)), 32)[0] for f in (0.15, 0.35, 0.5, 0.65, 0.85)]
    assert all(a < b for a, b in zip(values, values[1:])), (name, values)
    assert abs(values[2] - 0.5) < 0.08, (name, values)
    assert values[0] < 0.3 and values[-1] > 0.7, (name, values)
print("M04_generated_subd OK")
