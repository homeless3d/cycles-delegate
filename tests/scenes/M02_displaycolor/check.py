# hython check: displayColor per interpolation under an ambient light of 0.5, shaded by Karma's default surface. The values
# are Karma 22: region means of its render for the comparison gallery, 3x supersampled, 2026-11-10
# (they follow 0.197 x displayColor + 0.016 within 0.008).
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import silhouette

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(cx, dx):
    return img.getpixel(int(96 + (cx + dx) * 16), 32)[:3]

def near(got, want, name):
    assert all(abs(g - w) < 0.015 for g, w in zip(got, want)), f"{name}: got {got}, expected {want}"

near(at(-4.5, 0), (0.213, 0.019, 0.019), "constant")
near(at(-1.5, -0.8), (0.197, 0.017, 0.040), "vertex left (red-ish)")
near(at(-1.5, 0.8), (0.039, 0.017, 0.198), "vertex right (blue-ish)")
near(at(1.5, -0.5), (0.017, 0.215, 0.017), "uniform left (green)")
near(at(1.5, 0.5), (0.221, 0.221, 0.016), "uniform right (yellow)")
near(at(4.5, -0.8), (0.038, 0.198, 0.038), "facevarying left (green-ish)")
near(at(4.5, 0.8), (0.196, 0.038, 0.196), "facevarying right (magenta-ish)")
# The quads have no subdivisionScheme (USD default catmullClark). With the default boundary rule
# (edgeAndCorner) the corners stay put, so each quad is a full square like in Karma, not a rounded one.
def alpha(cx, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(32 - dy * 16))[3]

for cx in (-4.5, -1.5, 1.5, 4.5):
    for dx, dy in ((-0.9, -0.9), (0.9, -0.9), (0.9, 0.9), (-0.9, 0.9)):
        assert alpha(cx, dx, dy) > 0.99, f"quad at {cx}: corner ({dx}, {dy}) was rounded off (alpha {alpha(cx, dx, dy)})"
# Areas against Karma 22, which subdivides these quads too (default scheme) and keeps their corners
silhouette.check_areas(img, (-4.5, -1.5, 1.5, 4.5), [1294, 1452, 1452, 1285])
print("M02_displaycolor OK")
