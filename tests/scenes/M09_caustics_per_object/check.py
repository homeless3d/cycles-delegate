# hython check: Karma's Enable Caustics per object (primvars:karma:object:causticsenable, alias primvars:cycles:object:causticsenable; core
# patch 0041). It gates the caustics the object casts. Karma 22 (the scene of M08_light_paths, 512 spp; mean of the floor around the ball
# [28:36, 8:24] and under the panes [28:36, 40:56]):
#   case                                   ball floor   panes
#   caustics off everywhere                0.813        0.475
#   on in the render settings              3.413        0.383   (the panes now refract: Fresnel and their tint as glass)
#   on the ball only (the scene)           3.396        0.473
#   on in the settings, off on the ball    0.812        0.391
#   on the floor only                      0.809        0.475   (the receiver's value changes nothing)
#   on the panes only                      0.808        0.391
# Cycles makes the same decisions: each case equals its all-on or all-off render where Karma's does. The caustic itself is dimmer in Cycles
# (2.5 against 3.4, the difference M08_light_paths explains), so the cases are compared with Cycles' own all-on and all-off renders.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import variant
from m9props import over_prims

ON = "bool karma:object:causticsenable = 1"


def regions(img):
    a = img.get_pixels(oiio.FLOAT)[..., :3]
    return a[28:36, 8:24].mean(), a[28:36, 40:56].mean()


def flag(prims):
    return over_prims(*[(p, "", f'        bool primvars:karma:object:causticsenable = {v} (interpolation = "constant")') for p, v in prims])


def render(tag, lines="", prims=()):
    img, _, _ = variant.render(HERE, lines, tag, prims=flag(prims), meta="metersPerUnit = 1")
    return regions(img)


scene = regions(oiio.ImageBuf(sys.argv[1]))
off = render("all_off", prims=[("ball", 0)])
on = render("all_on", ON)
cases = {
    "on the ball only": (scene, (on[0], off[1])),
    "settings on, ball off": (render("ball_off", ON, [("ball", 0)]), (off[0], on[1])),
    "on the floor only": (render("floor_on", prims=[("ball", 0), ("floor", 1)]), off),
    "settings on, floor off": (render("floor_off", ON, [("floor", 0)]), on),
    "on the panes only": (render("panes_on", prims=[("ball", 0), ("panes", 1)]), (off[0], on[1])),
}
print("all off", off, "all on", on)
bad = []
for name, (got, want) in cases.items():
    print(f"{name:24s} ball floor {got[0]:.3f} (expected {want[0]:.3f})  panes {got[1]:.3f} (expected {want[1]:.3f})")
    for g, w in zip(got, want):
        if abs(g - w) > 0.06 * w + 0.01:
            bad.append(f"{name}: {got} against {want}")
assert on[0] > 2 * off[0], f"the caustic must brighten the floor by the ball: {on[0]} against {off[0]}"
assert not bad, "\n".join(bad)
print("M09_caustics_per_object OK")
