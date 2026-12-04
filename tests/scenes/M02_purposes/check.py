# hython check: only default and render purposes are drawn, and `includedPurposes` can change that.
# 16 px/unit, cubes of size 2. The variants below were also rendered with Karma 21 (same results): the
# render purpose is drawn whatever the list says, `proxy` and `guide` only when they are in it.
import os
import sys

import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib"))
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def filled(x):
    return img.getpixel(int(96 + x * 16), 32)[3] > 0.5

for name, x, expected in (("default", -4.5, True), ("render", -1.5, True),
                          ("proxy", 1.5, False), ("guide", 4.5, False)):
    assert filled(x) == expected, f"{name}: filled={filled(x)}, expected {expected}"

# other lists, as a variant of the same scene: (list, default, render, proxy, guide)
for tag, purposes, expected in [("all", '"default", "render", "proxy", "guide"', (True, True, True, True)),
                                ("proxy", '"proxy"', (False, False, True, False)),
                                ("default_proxy", '"default", "proxy"', (True, True, True, False)),
                                ("render", '"render"', (False, True, False, False))]:
    variant_img, _, _ = variant.render(os.path.dirname(os.path.abspath(__file__)), f"uniform token[] includedPurposes = [{purposes}]", tag)
    got = tuple(variant_img.getpixel(int(96 + x * 16), 32)[3] > 0.5 for x in (-4.5, -1.5, 1.5, 4.5))
    assert got == expected, f"includedPurposes [{purposes}]: {got}, expected {expected}"
print("M02_purposes OK")
