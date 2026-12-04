# hython check: the surface of prims without a material against Karma 22 (karma.json, recorded with
# RENDERER=BRAY_HdKarma tests/run_test.sh M03_default_surface /opt/hfs22.0). Karma's default is a Lambert diffuse of
# 0.4 times displayColor (1 without one) plus a colourless glossy lobe; the delegate's is calibrated on it
#. Only the inside of the prims is compared: Karma's coverage grows by a pixel or two at every
# silhouette (see M02_displaycolor), whatever the surface. Then cycles:match_karma_default_shader off must give back the
# plain diffuse of displayColor (0.8 without one).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import karmaref
import variant

ref = karmaref.Reference(HERE, block=1, mean=0.004, largest=0.012)
pixels = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert pixels.shape[:2] == (96, 256)


def ring(img, x, y, inner, outer):
    """Mean colour of the pixels between `inner` and `outer` pixels from the point (x, y) in scene units (16 px per unit)."""
    cx, cy = 128 + x * 16, 48 - y * 16
    ys, xs = np.mgrid[0:96, 0:256]
    d2 = (xs + 0.5 - cx) ** 2 + (ys + 0.5 - cy) ** 2
    return img[(d2 >= inner**2) & (d2 < outer**2)][:, :3].mean(0)


def rect(img, x0, x1, y0, y1):
    """Mean colour of the pixels between x0..x1 and y0..y1 in scene units."""
    return img[int(48 - y1 * 16):int(48 - y0 * 16), int(128 + x0 * 16):int(128 + x1 * 16)].reshape(-1, 4)[:, :3].mean(0)


SPHERES = (("none", -6), ("black", -3), ("grey", 0), ("white", 3), ("red", 6))
spheres = {name: ring(pixels, x, 1.5, 0, 6) for name, x in SPHERES}
# Middle and outer part of the spheres (radius 16 px), then the bottom row: the middle of the cube, of the three points
# together, of the tube curve and of the quad seen at 75 degrees (large enough to average Karma's noise)
patches = [ring(pixels, x, 1.5, r0, r1) for _, x in SPHERES for r0, r1 in ((6, 10), (10, 13.5))]
points = [ring(pixels, x, y, 0, 5) for x, y in ((-3.6, -1.1), (-2.4, -1.1), (-3, -2.1))]
patches += [ring(pixels, -6, -1.5, 0, 6), sum(points) / 3, rect(pixels, -0.9, 0.9, -1.75, -1.25), rect(pixels, 3.4, 5.6, -2.2, -0.8)]
ref.check("spheres", np.array([list(v) for v in spheres.values()])[None])
ref.check("patches", np.array([list(v) for v in patches])[None], mean=0.005, largest=0.015)
if not ref.recording:
    # no displayColor reads white, as in Karma; the glossy part has no colour
    assert abs(spheres["none"] - spheres["white"]).max() < 0.01, spheres
    assert spheres["black"].min() > 0.005 and abs(spheres["red"][1] - spheres["red"][2]) < 0.005, spheres

    # opt-out: Cycles' plain diffuse of the colour (0.8 without one), about 2.5 times brighter
    cycles, _, _ = variant.render(HERE, 'bool cycles:match_karma_default_shader = 0', "cycles", meta="metersPerUnit = 1")
    old = cycles.get_pixels(oiio.FLOAT)
    white, none, black = ring(old, 3, 1.5, 0, 6), ring(old, -6, 1.5, 0, 6), ring(old, -3, 1.5, 0, 6)
    print("cycles default: white", white, "none", none, "black", black)
    assert black.max() < 0.003, black
    assert abs(none - 0.8 * white).max() < 0.01, (none, white)
    assert (white > 2.2 * spheres["white"]).all(), (white, spheres["white"])
ref.finish()
print("M03_default_surface OK")
