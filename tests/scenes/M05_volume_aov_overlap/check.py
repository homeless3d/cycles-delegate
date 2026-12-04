# hython check: AOVs of overlapping volumes. Box VDBs absorbing 1 x density (rays cross 1.9 units) in front of a black
# backdrop, 16 px per unit; material `a` writes red to the AOV `probe` (a Karma AOV 2.0 input `aov:probe` of kma_volume):
#   px 20: a alone   px 60: a and b (no AOV) in the same place   px 100: a and g (green AOV) in the same place
# Karma composites each volume's AOV by its own share of the opacity: a alone 1 - exp(-1.9) = 0.850, a beside an equal
# volume 0.5 (1 - exp(-3.8)) = 0.489. Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 256 samples), mean of 6 x 6 px:
#   0.8490, 0.4822, (0.4779, 0.4983)
# Cycles (core patch 0017: the step's opacity shared in proportion to each volume's extinction) gives the analytic values;
# before, each AOV took the extinction of all volumes at the point (0.978 for a beside b).
import sys
import OpenImageIO as oiio

path = sys.argv[1]
images = {}
n = 0
while True:
    buf = oiio.ImageBuf(path, n, 0)
    if buf.has_error or buf.spec().width == 0:
        break
    images[buf.spec().channelnames[0].split(".")[0]] = buf
    n += 1
assert "probe" in images, list(images)
probe = images["probe"]
assert (probe.spec().width, probe.spec().height) == (120, 40)


def mean(x, y=20, size=6):
    pix = [probe.getpixel(i, j)[:3] for j in range(y - size // 2, y + size // 2) for i in range(x - size // 2, x + size // 2)]
    return [sum(p[c] for p in pix) / len(pix) for c in range(3)]


def near(label, got, want, tol=0.04):
    assert all(abs(g - w) <= tol * max(w, 0.1) for g, w in zip(got, want)), f"{label}: got {got}, want {want}"


near("a alone", mean(20), (0.8504, 0, 0))
near("a beside b", mean(60), (0.4888, 0, 0))
near("a beside g", mean(100), (0.4888, 0.4888, 0))
assert max(probe.getpixel(2, 2)[:3]) < 0.001 and max(probe.getpixel(40, 20)[:3]) < 0.001, "outside the boxes"
print("M05_volume_aov_overlap OK")
