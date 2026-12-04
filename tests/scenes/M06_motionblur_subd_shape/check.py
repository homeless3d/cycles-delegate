# hython check: a subdivided cube moved by `points` samples (top, refined on the CPU into a plain mesh with motion steps) and the same cube
# moved by a transform (bottom, diced by Cycles at render time) must give the same picture: the alpha of the top half equals the alpha of
# the bottom half flipped upside down (colour channels as well: the vertex colours of the cube are refined with it), to within the difference between the refined and the dicing surfaces (a uniform refinement
# level, no limit surface) and noise. Karma 22 sweeps columns 62..128 on the top cube and 62..130 on the bottom one.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
w, h = img.spec().width, img.spec().height
assert (w, h) == (192, 96)
total = worst = 0.0
count = 0
for y in range(h // 2):
    for x in range(w):
        pa, pb = img.getpixel(x, y), img.getpixel(x, h - 1 - y)
        d = max(abs(pa[0] - pb[0]), abs(pa[1] - pb[1]), abs(pa[2] - pb[2]), abs(pa[3] - pb[3]))
        total += d
        worst = max(worst, d)
        count += 1
mean = total / count
swept = [x for x in range(w) if img.getpixel(x, 24)[3] > 0.02]
assert swept and swept[-1] - swept[0] > 50, f"the cube does not sweep (columns {swept[:1]}..{swept[-1:]})"
assert abs(swept[0] - 62) <= 2 and abs(swept[-1] - 128) <= 2, f"swept columns {swept[0]}..{swept[-1]}, Karma 22 62..128"
assert mean < 0.01 and worst < 0.2, f"deformed and transformed cubes differ: mean {mean:.4f}, worst {worst:.3f}"
print(f"M06_motionblur_subd_shape OK (mean difference {mean:.4f}, worst {worst:.3f}, swept columns {swept[0]}..{swept[-1]})")
