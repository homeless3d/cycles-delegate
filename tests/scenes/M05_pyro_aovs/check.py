# hython check: the Karma pyro shader's AOV outputs (aov_fire, aov_scatter) exported with Karma AOV 2.0 nodes, as the
# Material Library writes them (Material outputs `pyro_fire` / `pyro_scatter`, kma_volume inputs `aov:pyro_fire` /
# `aov:pyro_scatter`, raw render vars), on three spheres of radius 1 (density 0..1 from the surface to the centre) in front
# of a black backdrop, 8 px per unit:
#   x=-3 (px 24): fire alone (no smoke)   x=0 (px 48): fire in smoke (density scale 2)   x=3 (px 72): scatter emission in smoke
# Karma writes a volume shader's AOV composited by opacity: the integral of value x luminance(extinction x transmittance)
# along the camera ray, premultiplied (measured: a constant 1 through an absorbing box gives 1 - T, emission alone 0, the
# weight is the Rec.709 luminance of the per-channel opacity). So fire without smoke writes 0. Values measured with Karma 22
# (BRAY_HdKarma 22.0.466, 256 samples), row 16:
#   pyro_fire  px 48 (3.292, 2.062, 1.172), px 44 (0.724, 0.286, 0.069)
#   pyro_scatter px 72 (0.706, 0.229, 0.071), px 68 (0.273, 0.089, 0.027)
# Cycles (core patch 0014) gave 3.567 / 0.746 and 0.722 / 0.265: its fire centre is about 9 % brighter than Karma's in the
# beauty too, hence 15 %.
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
assert "pyro_fire" in images and "pyro_scatter" in images, list(images)
beauty = images.get("R") or images.get("color")
for buf in images.values():
    assert (buf.spec().width, buf.spec().height) == (96, 32)


def px(name, x, y=16):
    return images[name].getpixel(x, y)[:3]


def near(label, got, want, tol):
    assert all(abs(g - w) <= tol * max(w, 0.1) for g, w in zip(got, want)), f"{label}: got {got}, Karma {want}"


near("pyro_fire fire in smoke, centre", px("pyro_fire", 48), (3.292, 2.062, 1.172), 0.15)
near("pyro_fire fire in smoke, 0.5 units", px("pyro_fire", 44), (0.724, 0.286, 0.069), 0.15)
near("pyro_scatter centre", px("pyro_scatter", 72), (0.706, 0.229, 0.071), 0.15)
near("pyro_scatter 0.5 units", px("pyro_scatter", 68), (0.273, 0.089, 0.027), 0.15)
# fire without smoke has no opacity: nothing in the AOV, but the beauty shows the fire
assert max(px("pyro_fire", 24)) < 0.01 and beauty.getpixel(24, 16)[0] > 1.0, (px("pyro_fire", 24), beauty.getpixel(24, 16))
# each AOV only where its part of the shader is on, nothing outside the spheres
assert max(px("pyro_scatter", 48)) < 0.01 and max(px("pyro_fire", 72)) < 0.01, (px("pyro_scatter", 48), px("pyro_fire", 72))
for x in (4, 36, 60, 92):
    assert max(px("pyro_fire", x)) < 0.01 and max(px("pyro_scatter", x)) < 0.01, x
print("M05_pyro_aovs OK")
