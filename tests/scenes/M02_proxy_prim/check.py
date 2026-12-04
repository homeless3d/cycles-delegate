# hython check: `proxyPrim` does not change what is drawn. 16 px/unit, cubes of size 2 at x = -4.5, -1.5, 1.5, 4.5:
# hires (render, proxyPrim -> lowres), lowres (proxy), orphan (proxy), dangling (render, proxyPrim -> a prim that does not exist).
# Expected values are what Karma 21 draws for the same scene and lists (measured; Karma 22 pending): only the purposes asked for
# are drawn, whatever the relationship says. In particular the render cube is not hidden when its proxy is included.
import os
import sys

import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib"))
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)


def drawn(image):
    return tuple(image.getpixel(int(96 + x * 16), 32)[3] > 0.5 for x in (-4.5, -1.5, 1.5, 4.5))


assert drawn(img) == (True, False, False, True), drawn(img)
for tag, purposes, expected in [("proxy_too", '"default", "render", "proxy"', (True, True, True, True)),
                                ("proxy_only", '"proxy"', (False, True, True, False))]:
    got = drawn(variant.render(os.path.dirname(os.path.abspath(__file__)), f"uniform token[] includedPurposes = [{purposes}]", tag)[0])
    assert got == expected, f"includedPurposes [{purposes}]: {got}, expected {expected}"
print("M02_proxy_prim OK")
