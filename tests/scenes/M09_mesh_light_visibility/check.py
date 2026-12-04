# hython check: render visibility of an emissive mesh (an emissive material, and /World/luxpanel: a UsdLux mesh light, swapped in
# by the check). Cycles applies the object's ray visibility to emission sampling, so a hidden panel stops lighting the rays it
# is hidden from. Karma 22 / Cycles on the emissive panel (red of the region; floor under it, and the mirror wall beside it):
#   expression  panel seen   floor lit   mirror lit      (lit = above 0.8 of the default render, not lit = below 0.6, mirror 0.82)
#   none        Y            Y           Y     (Karma .59 / .53 / .22)
#   -primary    N            Y           Y
#   primary     Y            N           N     (floor .25, mirror .15)
#   -diffuse    -            N           N
#   -reflect    -            Y           Y
#   shadow      N            N           N
#   diffuse     -            Y           Y
# `-` : the panel itself is not sampled in those renders, as in Karma's table.
# The UsdLux mesh light behaves the same in Karma 22 (floor .29 / 0 / .29 and panel 1.06 / 1.06 / 0 for none, primary and -primary on
# the floor and the panel) except that Karma draws the panel dimmer (0.18) with "primary"; that pixel value is not checked.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9props import box_mean, over_prims, render_layers
from m9vis import vis_attr

W, H = 128, 96
box = lambda x0, y0, x1, y1: (int(x0 * W), int(x1 * W), int(y0 * H), int(y1 * H))
REGION = dict(floor=box(.20, .55, .45, .75), panel=box(.22, .13, .38, .24), mirror=box(.55, .20, .75, .45))
red = lambda L, r: float(box_mean(L, "C", REGION[r])[0])

EXPR = {"noprimary": "-primary", "primary": "primary", "nodiffuse": "-diffuse", "noreflect": "-reflect", "shadowonly": "shadow", "diffuseonly": "diffuse"}
# panel seen, floor lit, mirror lit (None: not decided)
TRUTH = {"noprimary": (False, True, True), "primary": (True, False, False), "nodiffuse": (None, False, False),
         "noreflect": (None, True, True), "shadowonly": (False, False, False), "diffuseonly": (None, True, True)}

# the same stage with the emissive mesh replaced by the UsdLux mesh light
SWAP = (("panel", "(active = false)", ""), ("luxpanel", "(active = true)", ""))


def run(label, base, prim, swap=()):
    default = base
    rows = {"default": default}
    for tag, expr in EXPR.items():
        L = render_layers(HERE, "", f"{label}_{tag}", prims=over_prims(*[e for e in swap if e[0] != prim], (prim, "(active = true)" if swap else "", vis_attr(expr, tag == "noprimary"))))
        rows[tag] = dict(panel=red(L, "panel"), floor=red(L, "floor"), mirror=red(L, "mirror"))
    print(label)
    for tag, v in rows.items():
        print("  %-12s panel %.3f  floor %.3f  mirror %.3f" % (tag, v["panel"], v["floor"], v["mirror"]))
    # Karma 22's floor is 0.29 with the mesh light (whose surface is the default one: about 0.3 here too)
    assert default["panel"] > 0.3 and default["floor"] > 0.2, f"{label}: the panel lights the floor: {default}"
    wrong = []
    for tag, (panel, floor, mirror) in TRUTH.items():
        v = rows[tag]
        if panel is not None and not (label == "lux" and tag == "primary") and (v["panel"] > 0.3 * default["panel"]) != panel:
            wrong.append(f"{label} {tag}: panel {v['panel']:.3f}, should be {'seen' if panel else 'hidden'}")
        if (v["floor"] > 0.8 * default["floor"]) != floor:
            wrong.append(f"{label} {tag}: floor {v['floor']:.3f} against {default['floor']:.3f}, should be {'lit' if floor else 'not lit'}")
        if (v["mirror"] > 0.82 * default["mirror"]) != mirror:
            wrong.append(f"{label} {tag}: mirror {v['mirror']:.3f} against {default['mirror']:.3f}, should be {'lit' if mirror else 'not lit'}")
    assert not wrong, "\n".join(wrong)


emissive = read_layers(sys.argv[1])[0]
run("emissive", dict(panel=red(emissive, "panel"), floor=red(emissive, "floor"), mirror=red(emissive, "mirror")), "panel")
lux = render_layers(HERE, "", "lux_default", prims=over_prims(*SWAP))
run("lux", dict(panel=red(lux, "panel"), floor=red(lux, "floor"), mirror=red(lux, "mirror")), "luxpanel", swap=SWAP)
print("M09_mesh_light_visibility OK")
