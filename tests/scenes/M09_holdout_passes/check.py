# hython check: Karma's `holdout;X` and `holdouts;X` (core patch 0011), in Matte and in Shadow Catcher mode: X as if the ground were not a holdout, only on the pixels where it is the
# first hit, alpha 1 there and 0 elsewhere. The plain vars and the beauty stay as they are, and with no holdout in the scene these passes are all 0.
# Against Karma with blocks; against the same ground rendered with no holdout, pixel by pixel. Karma's spheres come out about 7% smaller than the
# camera says (radius 19.1 px against 20.6 px, from the area of the alpha): its Sphere prim is a Catmull-Clark limit inside the sphere, which the delegate
# now draws too (M02_implicit_sphere). The sun's glint on the chrome ball (one pixel of about 200 here, about 3 in Karma, whose samples are clamped
# to its colour limit) is cut at 1 in the beauty.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import karmaref
import variant
from exrlayers import read_layers

HOLDOUTS = ("h_beauty", "hs_beauty", "hs_cdl", "hs_cdnl", "hs_cdal", "h_cdl", "h_cdnl", "h_cgl")
# what each of them is with no holdout in the scene
SAME = {"h_beauty": "C", "hs_beauty": "C", "hs_cdl": "plain_cdl", "h_cdl": "plain_cdl", "hs_cdnl": "plain_cdnl", "h_cdnl": "plain_cdnl"}
ref = karmaref.Reference(HERE, block=16, mean=0.02, largest=0.16)


def compare(tag, layers):
    ref.check(f"{tag}_C", np.minimum(layers["C"][..., :4], 1), mean=0.03)  # the chrome ball and the silhouettes
    for name in HOLDOUTS:
        ref.check(f"{tag}_{name}", layers[name][..., :4])
    # rgb only: Karma's plain vars carry the coverage in their alpha, the delegate writes 1. Largest: a catcher does not light the balls in Karma (`CD.+L` on the red one 0 against 0.17)
    # and it does in Cycles, which treats it as a regular object for secondary rays.
    for name in ("plain_cdl", "plain_cdnl"):
        ref.check(f"{tag}_{name}", layers[name][..., :3], largest=0.2)


def render(tag, mode):
    prims = f"""
over "World"
{{
    over "ground"
    {{
        int primvars:karma:object:holdoutmode = {mode} (interpolation = "constant")
    }}
}}
"""
    variant.render(HERE, "", tag, renderer=ref.renderer, prims=prims, meta="metersPerUnit = 1")
    out = os.path.join(os.path.dirname(os.path.dirname(HERE)), "out", os.path.basename(HERE), "variants")
    return read_layers(os.path.join(out, tag + ".exr"))[0]


matte, _ = read_layers(sys.argv[1])
compare("matte", matte)
catcher = render("catcher", 2)
compare("catcher", catcher)
none = render("none", 0)
compare("none", none)
ref.finish()

if not ref.recording:
    assert np.abs(np.stack([none[n] for n in HOLDOUTS])).max() < 1e-4, "no holdout: nothing in the holdout passes"
    ground = none["C"][..., 3] > 0.999
    ground &= matte["C"][..., 3] < 1e-3  # whole pixels of the ground, not behind a ball
    objects = (none["C"][..., 3] > 0.999) & (matte["C"][..., 3] > 0.999)
    assert ground.sum() > 2000 and objects.sum() > 1000
    for tag, layers in (("matte", matte), ("catcher", catcher)):
        assert np.allclose(layers["h_beauty"][..., :4], layers["hs_beauty"][..., :4], atol=1e-5), f"{tag}: the two names are the same"
        for name, plain in SAME.items():
            difference = np.abs(layers[name][..., :3] - none[plain][..., :3])[ground].mean()
            assert difference < 0.002, f"{tag}: {name} is {plain} with no holdout, off by {difference}"
        for name in HOLDOUTS:
            assert np.abs(layers[name][ground][:, 3] - 1).max() < 1e-3, f"{tag}: {name} covers the ground"
            assert np.abs(layers[name][objects]).max() < 1e-3, f"{tag}: {name} has nothing on the objects"
        for name in ("C", "plain_cdl", "plain_cdnl"):
            assert np.abs(layers[name][ground][:, :3]).max() < 1e-3, f"{tag}: {name} stays 0 on the holdout"
            # the balls still see the ground, in the chrome and in what bounces off it (a catcher, Karma's Background holdout,
            # as its plate: its albedo, not lit by the lights, as Karma; patch 0040, M09_illuminate_holdouts)
            difference = np.abs(layers[name][..., :3] - none[name][..., :3])[objects].mean()
            assert difference < (0.02 if tag == "matte" else 0.04), f"{tag}: {name} on the objects changed by {difference}"
        assert np.abs(layers["depth"] - none["depth"])[ground].max() < 1e-3, f"{tag}: depth on the holdout"
print("M09_holdout_passes OK")
