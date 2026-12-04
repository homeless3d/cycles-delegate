# hython check: render visibility on every prim type that takes its own path through the delegate: an implicit sphere, curves,
# points, a NURBS patch, a volume and a PointInstancer with two instances, in a row over a floor under /World/objs, lit by a sun
# whose shadows fall to the right and back. For each object three renders hide it, one at a time:
#   E  from every ray (`` empty: neither the object nor its shadow)      D  is the scene itself, as authored
#   P  from the camera (`-primary`: the object leaves the image, its shadow stays)
#   S  from shadow rays (`-shadow`: the object stays, the floor loses its shadow)
# Regions, from the images themselves:
#   body    where D and P differ (the object seen by the camera)
#   shadow  where P and E differ by more than 0.08 outside every object's body (what the object's shadow does to the floor)
# (An absorbing volume keeps part of its effect on the floor under `-shadow`: it also takes bounce light, which only diffuse
# rays carry; its share is 0.4 where solid objects give 0.9 and more, hence the threshold of 0.3.)
# P must equal E on the body and D on the shadow; S must equal D on the body and E on the shadow. The same is checked with the
# expressions authored on /World/objs (a constant primvar every object inherits) and `primary` there (every shadow gone).
# Karma 22 and Cycles agree on every case of the visibility table of M09_ray_visibility; here the new part is the delegate's code
# path per prim type.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers
from m9props import over_prim, render_layers
from m9vis import vis_attr

OBJECTS = ["sphere", "curves", "points", "nurbs", "volume", "instances"]
D = read_layers(sys.argv[1])[0]["C"]


def render(prim, expression, tag):
    return render_layers(HERE, "", "pt_" + tag, prims=over_prim(prim, vis_attr(expression)))["C"]


def diff(a, b):
    return np.abs(a - b).sum(axis=2)  # rgb and alpha


def dilate(mask, n=3):
    out = mask.copy()
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


single = {}
for name in OBJECTS:
    path = "objs/" + name
    single[name] = dict(E=render(path, "", name + "_E"), P=render(path, "-primary", name + "_P"), S=render(path, "-shadow", name + "_S"))
body = {n: diff(D, v["P"]) > 0.15 for n, v in single.items()}
solid = dilate(np.any(list(body.values()), axis=0))
problems = []


def judge(label, name, image, want_body_gone, want_shadow_gone, others=None):
    """`image` hides the object from the camera (want_body_gone) and / or from shadow rays (want_shadow_gone)."""
    E = single[name]["E"]
    b = body[name]
    s = (diff(single[name]["P"], E) > 0.08) & ~solid
    assert b.sum() > 20 and s.sum() > 12, f"{name}: body {b.sum()} px, shadow {s.sum()} px"
    # how much of what hiding the object from every ray (E) changes against the scene (D) the image changes too, in the body
    # region and in the shadow region: 1 = as E (gone), 0 = as D (still there)
    body_gone = diff(image, D)[b].mean() / max(diff(E, D)[b].mean(), 1e-6)
    shadow_gone = diff(image, D)[s].mean() / max(diff(E, D)[s].mean(), 1e-6)
    print("%-10s %-22s body gone %.2f  shadow gone %.2f" % (name, label, body_gone, shadow_gone))
    for what, share, gone in (("body", body_gone, want_body_gone), ("shadow", shadow_gone, want_shadow_gone)):
        if gone != (share > 0.3):
            problems.append(f"{name} {label}: the {what} should {'be gone' if gone else 'stay'} ({share:.2f})")


for name in OBJECTS:
    judge("-primary", name, single[name]["P"], True, False)
    judge("-shadow", name, single[name]["S"], False, True)
for tag, expression, body_gone, shadow_gone in (("-primary", "-primary", True, False), ("primary", "primary", False, True)):
    image = render("objs", expression, "objs_" + ("noprimary" if tag == "-primary" else "primary"))
    for name in OBJECTS:
        judge(tag + " on /World/objs", name, image, body_gone, shadow_gone)
assert not problems, "\n".join(problems)
print("M09_visibility_prim_types OK")
