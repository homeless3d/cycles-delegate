# hython check: Karma's Treat As Light Source (scene.usda), core patch 0032. Karma 22 (22.0.466, 64 samples), wall under each panel:
#   diffuse limit 0: authored 0 0.0001, not authored 0.0012, authored 1 0.0555 (a panel that is not a light is found only by a ray
#   that bounces, one bounce more than the limit allows);
#   diffuse limit 1: 0.0550, 0.0587, 0.0566 (the bounce is allowed: all three light the wall).
# Cycles samples emission as a light unless the object authors 0 (or the Render Settings' fallback is 0): the panel without a value
# lights the wall at limit 0 too (about 0.056; Karma's default is 0). That is the delegate's choice, kept for the noise.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant


def under(img):
    return [sum(img.getpixel(x, y)[0] for x in range(x0, x0 + 16) for y in range(56, 72)) / 256 for x0 in (24, 88, 152)]


img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)
no, unset, yes = under(img)
print(f"diffuse limit 0: authored 0 {no:.4f}, not authored {unset:.4f}, authored 1 {yes:.4f}")
assert no <= 0.005, f"authored 0 at diffuse limit 0: {no:.4f}, Karma 0.0001"
assert abs(yes - 0.0555) <= 0.1 * 0.0555, f"authored 1: {yes:.4f}, Karma 0.0555"
assert abs(unset - 0.0555) <= 0.1 * 0.0555, f"not authored: {unset:.4f}, Cycles samples it as authored 1"

one, _, _ = variant.render(HERE, "float karma:object:diffuselimit = 1", "diffuselimit_1")
values = under(one)
print("diffuse limit 1:", " ".join(f"{v:.4f}" for v in values))
for v, k in zip(values, (0.0550, 0.0587, 0.0566)):
    assert abs(v - k) <= 0.1 * k, f"diffuse limit 1: {v:.4f}, Karma {k}"

# The Render Settings' value is the fallback of every object without its own (here the middle panel)
fallback, _, _ = variant.render(HERE, "token karma:object:treat_as_lightsource = \"No\"", "fallback_no")
no, unset, yes = under(fallback)
print(f"fallback No: {no:.4f} {unset:.4f} {yes:.4f}")
assert no <= 0.005 and unset <= 0.005 and abs(yes - 0.0555) <= 0.1 * 0.0555, (no, unset, yes)
print("M09_treat_as_lightsource OK")
