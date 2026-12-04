# hython check: Karma AOV 2.0 on surfaces and volumes (an input `aov:probe` of the shader on the terminal, as a Karma
# Material Builder writes it), 16 px per unit, under a dome of 1. Columns of 2 x 2 units, 40 px apart:
#   px 20: an opaque quad writing (0.2, 0.5, 0.8)
#   px 60: a quad of opacity 0.5 writing red in front of an opaque quad writing green
#   px 100: a glass quad (transmission 1) writing red in front of the green one
#   px 140: a box VDB absorbing 1 x density with only the Material output `probe` (no shader input)
#   px 180: the same box with the kma_volume input
# Karma composites AOVs by opacity along the camera ray: the half-transparent quad gives (0.5, 0.5, 0), glass counts as
# opaque, the volume gives 1 - exp(-1.9), the Material output alone writes nothing, and the AOV is premultiplied by coverage
# (a 32 x 32 px quad in a 40 x 40 box: 0.64). Values measured with Karma 22 (BRAY_HdKarma 22.0.466, 64 samples):
#   (0.2, 0.5, 0.8), (0.5, 0.5, 0), (1, 0, 0), 0, (0.8481, 0, 0); 40 x 40 box at px 20: (0.128, 0.32, 0.512)
# Cycles wrote the first surface hit with alpha above 0.5 before core patch 0017: (1, 0, 0) for the half-transparent quad.
# Rendered with cycles:shading_system osl: the AOV Output layers are renderer outputs of the OSL group (core patch 0017).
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
assert (probe.spec().width, probe.spec().height) == (200, 40)


def mean(x, y=20, size=6):
    pix = [probe.getpixel(i, j)[:3] for j in range(y - size // 2, y + size // 2) for i in range(x - size // 2, x + size // 2)]
    return [sum(p[c] for p in pix) / len(pix) for c in range(3)]


def near(label, got, want, tol=0.03):
    assert all(abs(g - w) <= tol * max(w, 0.1) for g, w in zip(got, want)), f"{label}: got {got}, Karma {want}"


near("opaque", mean(20), (0.2, 0.5, 0.8))
near("opacity 0.5 over green", mean(60), (0.5, 0.5, 0.0), 0.06)
near("glass over green", mean(100), (1.0, 0.0, 0.0))
near("Material output only", mean(140), (0.0, 0.0, 0.0))
near("volume", mean(180), (0.8481, 0.0, 0.0), 0.04)
near("coverage", mean(20, 20, 40), (0.128, 0.32, 0.512))
print("M07_karma_aov_surface_osl OK")
