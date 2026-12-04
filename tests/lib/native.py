"""Checks a render of a native Cycles node scene (tests/scenes/M04_native_*; tools/native_scenes.py writes them).

expected.json lists the cases with the pixel of each quad's centre; the mean and standard deviation of the 20 x 20 px
centre region must match Blender's Cycles (key "blender", measured by tools/blender_native_compare.py) and the analytic
`want` of the case when there is one. A case without "blender" (skipped in Blender) needs a `want`.
"""
import json
import os

import OpenImageIO as oiio

HALF = 10


def region(img, cx, cy):
    pix = [img.getpixel(cx + dx, cy + dy)[:3] for dy in range(-HALF, HALF) for dx in range(-HALF, HALF)]
    n = len(pix)
    mean = [sum(p[c] for p in pix) / n for c in range(3)]
    std = [(sum((p[c] - mean[c]) ** 2 for p in pix) / n) ** 0.5 for c in range(3)]
    return mean, std


def check(exr, folder, name):
    exp = json.load(open(os.path.join(folder, "expected.json")))
    img = oiio.ImageBuf(exr)
    assert (img.spec().width, img.spec().height) == (exp["width"], exp["height"]), (img.spec().width, img.spec().height)
    failures = []
    for c in exp["cases"]:
        mean, std = region(img, c["px"], c["py"])
        shown = f"{c['name']}: mean {[round(x, 4) for x in mean]} std {[round(x, 4) for x in std]}"
        if any(x != x or abs(x) > 1e6 for x in mean):
            failures.append(shown + " (not finite)")
            continue
        if c.get("bounds"):
            lo, hi = c["bounds"]
            if any(not lo <= g <= hi for g in mean):
                failures.append(f"{shown} outside {c['bounds']}")
        if c.get("want") is not None:
            want = c["want"] if isinstance(c["want"], list) else [c["want"]] * 3
            if any(abs(g - w) > max(c["tol"] * abs(w), 0.012) for g, w in zip(mean, want)):
                failures.append(f"{shown} != analytic {want}")
        if "blender" in c:
            bm, bs = c["blender"]["mean"], c["blender"]["std"]
            if any(abs(g - w) > max(c["tol"] * abs(w), 0.02) for g, w in zip(mean, bm)):
                failures.append(f"{shown} != Blender mean {[round(x, 4) for x in bm]}")
            if any(abs(g - w) > max(c.get("std_tol", 0.35) * w, 0.03) for g, w in zip(std, bs)):
                failures.append(f"{shown} != Blender std {[round(x, 4) for x in bs]}")
        elif c.get("want") is None and not c.get("bounds"):
            failures.append(f"{c['name']}: no reference value")
    assert not failures, "\n" + "\n".join(failures)
    print(f"{name} OK ({len(exp['cases'])} cases)")
