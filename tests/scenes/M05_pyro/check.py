# hython check: Karma pyro shader (kma_pyroshader graph, expanded by Houdini into MaterialX nodes, kma_ramp_*
# nodes and ND_blackbody) on three spheres of radius 1 (density 0..1 from the surface to the centre,
# temperature 0..2) in front of an emissive backdrop of 1.0, 8 px per unit:
#   x=-3 (px 24): smoke, density scale 2 with a density ramp
#   x= 0 (px 48): fire only, blackbody colour (temperature scale 2500 K), constant intensity mode
#   x= 3 (px 72): smoke with absorption colour (1, 0.5, 0.25)
# Expected values were measured with Karma 21 (BRAY_HdKarma, 256 samples; Karma 22.0.466 gives the same: fire centre
# (6.446, 4.357, 2.874), tinted smoke (0.982, 0.52, 0.379), 0.267 / 0.0 / 0.35 at 20 / 24 / 28; the check passes on its image). Karma's own sampling of the volumes is noisy and
# asymmetric off-centre (fire at +-0.5 units differs by a factor 2 between the two sides), so only the
# centre pixel of the fire and the tinted smoke are compared; the smoke ramp is checked for shape.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 32)
px = lambda x, y=16: img.getpixel(x, y)[:3]


def near(name, got, want, tol):
    assert all(abs(g - w) <= tol * max(w, 0.05) for g, w in zip(got, want)), f"{name}: got {got}, Karma {want}"


assert max(abs(c - 1.0) for c in px(5, 5)) < 0.01 and max(abs(c - 1.0) for c in px(90, 5)) < 0.01, "backdrop"
near("fire centre", px(48), (6.486, 4.400, 2.917), 0.06)
near("tinted smoke centre", px(72), (0.982, 0.510, 0.367), 0.08)
near("tinted smoke 0.5 units", px(68), (0.988, 0.637, 0.511), 0.12)
# the smoke is darkest in the middle and clear outside: Karma gives 0.26 / 0.0 / 0.37 at 20 / 24 / 28
left, mid, right = px(20)[0], px(24)[0], px(28)[0]
assert mid < left < 0.6 and mid < right < 0.6, (left, mid, right)
assert px(14)[0] > 0.98 and px(34)[0] > 0.98, "smoke is bounded by the sphere"
print("M05_pyro OK")
