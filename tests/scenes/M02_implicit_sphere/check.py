# hython check: a Sphere prim is drawn as Karma draws it, UsdImaging's sphere mesh refined as a Catmull-Clark surface:
# 0.921 of the radius across the equator, 0.985 along the poles (Karma 21; the limit surface of that mesh, computed
# with Houdini's Subdivide SOP, is 0.9211 and 0.9850). Outline from the alpha, shading against Karma 21 (karma.json,
# recorded with RENDERER=BRAY_HdKarma tests/run_test.sh M02_implicit_sphere): interior of both spheres.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref

ref = karmaref.Reference(HERE, block=1, mean=0.002, largest=0.006)
img = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert img.shape[:2] == (96, 256), img.shape
alpha = img[..., 3]


def half_extents(x):
    """Half width and half height in units of the sphere centred at x (32 px per unit), from the alpha."""
    cx = int(128 + x * 32)
    a = alpha[:, cx - 40:cx + 40]
    return a.sum(axis=1).max() / 64, a.sum(axis=0).max() / 64


for name, x, want in (("poles to the camera", -2, (0.921, 0.921)), ("poles across", 2, (0.985, 0.921))):
    got = half_extents(x)
    print(name, "half extents", np.round(got, 3))
    if not ref.recording:
        assert all(abs(g - w) < 0.012 for g, w in zip(got, want)), (name, got, want)


def disc(x, inner, outer):
    """Mean colour between `inner` and `outer` (fractions of 0.921, the equator) from the centre of the sphere at x."""
    cx, cy = 128 + x * 32, 48
    ys, xs = np.mgrid[0:96, 0:256]
    r = np.hypot(xs + 0.5 - cx, ys + 0.5 - cy) / (0.921 * 32)
    return img[(r >= inner) & (r < outer)][:, :3].mean(0)


rings = [disc(x, lo, hi) for x in (-2, 2) for lo, hi in ((0, 0.3), (0.3, 0.6), (0.6, 0.8), (0.8, 0.92))]
ref.check("rings", np.array([list(v) for v in rings])[None])
ref.finish()
print("M02_implicit_sphere OK")
