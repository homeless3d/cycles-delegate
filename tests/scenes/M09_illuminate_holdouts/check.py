# hython check: Karma's Illuminate Background Holdout (inputs:karma:light:illumbackground, alias inputs:cycles:light:illuminate_holdouts)
# on a Background holdout ground (karma:object:holdoutmode 2), core patch 0040. The scene has it on the sun; check.py renders it off on both
# lights, on the dome only, on both, and the Cycles name on the sun. Regions (pixel boxes x0, x1, y0, y1) as M09_shadow_catcher; chrome_ground
# is the chrome ball's lower half, which reflects the ground. Karma 22 (the same scene, 128 spp; Karma 21 gives the same numbers):
#   lights on       shadow AOV lit / under the ball   red ball   chrome_ground
#   none            0.014 / 0.414                     0.997      0.394   the plate: the ground's albedo (0.5 x 0.97), lit by no light
#   sun (scene)     0.043 / 0.194                     1.043      0.552   the sun's shadow leaves the AOV, its light comes onto the plate
#   dome            0.000 / 0.523                     1.021      0.474
#   both            0.000 / 0.000                     1.068      0.638
#   ground not a holdout                              1.009      0.440
# The holdout itself stays out of the image (alpha 0) in every case. Cycles (patch 0040): within 0.05 on the shadow and 0.02 on chrome_ground.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
from exrlayers import read_layers
from m9props import box_mean, over_prims, render_layers

BOX = dict(lit=(0, 128, 72, 96), umbra=(56, 72, 40, 56), ball=(20, 40, 24, 40), chrome_ground=(88, 104, 36, 44))
KARMA = {  # shadow lit, shadow under the ball, ball red, chrome_ground
    "sun": (0.043, 0.194, 1.043, 0.552),
    "none": (0.014, 0.414, 0.997, 0.394),
    "dome": (0.000, 0.523, 1.021, 0.474),
    "both": (0.000, 0.000, 1.068, 0.638),
}


def lights(sun, dome, attr="inputs:karma:light:illumbackground"):
    return over_prims(("sun", "", f"        bool inputs:karma:light:illumbackground = 0\n        bool {attr} = {sun}"),
                      ("dome", "", f"        bool inputs:karma:light:illumbackground = {dome}"))


def measure(layers):
    m = lambda name, box: box_mean(layers, name, BOX[box])
    for box in ("lit", "umbra"):
        c = m("C", box)
        assert c[3] < 0.01 and c[:3].max() < 0.01, f"the holdout must stay out of the image ({box}): {c}"
    return m("shadow", "lit")[0], m("shadow", "umbra")[0], m("C", "ball")[0], m("C", "chrome_ground")[0]


rows = {"sun": measure(read_layers(sys.argv[1])[0])}
rows["none"] = measure(render_layers(HERE, "", "none", prims=lights(0, 0)))
rows["dome"] = measure(render_layers(HERE, "", "dome", prims=lights(0, 1)))
rows["both"] = measure(render_layers(HERE, "", "both", prims=lights(1, 1)))
rows["sun, Cycles name"] = measure(render_layers(HERE, "", "cycles_name", prims=lights(1, 0, "inputs:cycles:light:illuminate_holdouts")))
bad = []
print("%-18s %-28s %s" % ("lights on", "Cycles", "Karma 22"))
for name, got in rows.items():
    want = KARMA[name.split(",")[0]]
    print("%-18s %-28s %s" % (name, " ".join("%.3f" % v for v in got), " ".join("%.3f" % v for v in want)))
    for i, tol in enumerate((0.05, 0.06, 0.04 * want[2], 0.02)):
        if abs(got[i] - want[i]) > tol:
            bad.append(f"{name}: value {i} is {got[i]:.3f}, Karma 22 {want[i]:.3f}")
assert not bad, "\n".join(bad)
cg = {name: v[3] for name, v in rows.items()}
assert cg["none"] < cg["dome"] < cg["sun"] < cg["both"], f"each light that illuminates holdouts adds to the reflected plate: {cg}"
print("M09_illuminate_holdouts OK")
