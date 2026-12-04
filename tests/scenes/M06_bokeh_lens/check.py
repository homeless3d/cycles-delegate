# hython check: the bokeh of a kma_physicallens (see scene.usda) against Karma 22's: a polygon of five sides (the scene), a disc, the
# polygon turned 30 degrees (`bokeh_rot`), squeezed in y (`anisotropy` 0.5), squeezed and turned (the squeeze turns with it: core
# patch 0025), and the image of an F (`bokeh_map`, bokeh_F.png from tools/make_m6_lens_scenes.py). Karma's polygon has its flat side
# up (lens.h, karma_lens_polybokeh), Cycles' at +x: the delegate turns it by 90 degrees. Karma's highlight is flat at the emitter's
# radiance and a little larger (see M06_bokeh), so shapes are compared, not pixels: the area of the highlight (above half its
# plateau) against the disc's, the angle of its lobes (modulo 72 degrees), the ratio of its height to its width, the direction of
# its long axis and where its centroid lies in its bounding box (which shows a flipped or turned F). With 1024 samples in both.
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
from numpy.lib.stride_tricks import sliding_window_view
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
BINS = 72


def shape(img):
    """Area above half the plateau, phase of the lobes modulo 72 degrees (None for a round outline), height / width."""
    a = img.get_pixels(oiio.FLOAT)[:, :, :3].mean(axis=2)
    sm = sliding_window_view(a, (5, 5)).mean(axis=(2, 3))
    threshold = 0.5 * np.sort(sm.ravel())[-300]
    ys, xs = np.nonzero(sm > threshold)
    cx, cy = xs.mean(), ys.mean()
    r = []
    for i in range(BINS):
        angle = math.radians((i + 0.5) * 360 / BINS)
        d = 40.0
        while d > 0:
            x, y = int(round(cx + d * math.cos(angle))), int(round(cy - d * math.sin(angle)))
            if 0 <= x < sm.shape[1] and 0 <= y < sm.shape[0] and sm[y, x] > threshold:
                break
            d -= 0.25
        r.append(d)
    r = np.array(r)
    r = (np.roll(r, 1) + 2 * r + np.roll(r, -1)) / 4
    # lobes: the fifth harmonic of the outline radius gives their phase
    k = np.arange(BINS) * 2 * math.pi / BINS + math.pi / BINS
    c5 = complex(float((r * np.cos(5 * k)).sum()), float((r * np.sin(5 * k)).sum()))
    phase = (math.degrees(math.atan2(c5.imag, c5.real)) / 5) % 72 if abs(c5) > 0.15 * BINS else None
    # long axis (degrees, y up) and the centroid in the bounding box (-0.5 to 0.5, y up)
    dx, dy = xs - cx, cy - ys
    axis = math.degrees(0.5 * math.atan2(2 * (dx * dy).mean(), (dx * dx).mean() - (dy * dy).mean())) % 180
    off = ((cx - xs.min()) / (xs.max() - xs.min() + 1) - 0.5, (ys.max() - cy) / (ys.max() - ys.min() + 1) - 0.5)
    return {"area": int(len(xs)), "phase": phase, "aspect": float((ys.max() - ys.min() + 1) / (xs.max() - xs.min() + 1)),
            "axis": float(axis), "offset": [float(off[0]), float(off[1])]}


def lens(extra):
    return f'''
over "World"
{{
    over "lens"
    {{
        over "shader"
        {{
            {extra}
        }}
    }}
}}
'''


shapes = {"poly5": shape(oiio.ImageBuf(sys.argv[1]))}
for tag, extra in {"circle": 'string inputs:bokeh_shape = "circle"', "poly5_rot30": "float inputs:bokeh_rot = 30",
                   "poly5_aniso": "float inputs:anisotropy = 0.5",
                   "poly5_aniso_rot30": "float inputs:anisotropy = 0.5\n            float inputs:bokeh_rot = 30",
                   "map": f'string inputs:bokeh_shape = "map"\n            asset inputs:bokeh_map = @{os.path.join(HERE, "bokeh_F.png")}@'}.items():
    img, _, _ = variant.render(HERE, "", tag, prims=lens(extra), renderer=RENDERER)
    shapes[tag] = shape(img)
for tag, s in shapes.items():
    s["area_ratio"] = s["area"] / shapes["circle"]["area"]
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(shapes, open(path, "w"), indent=1)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
for tag, s in shapes.items():
    k = karma[tag]
    print(f"{tag}: area {s['area_ratio']:.3f} of the disc (Karma {k['area_ratio']:.3f}), lobes at {s['phase']} (Karma {k['phase']}), "
          f"height / width {s['aspect']:.3f} (Karma {k['aspect']:.3f})")
    # Karma's highlight reaches half the emitter's image further (M06_bokeh), which rounds and enlarges a polygon more than the disc:
    # 0.818 against the sharp pentagon's 0.757, where Cycles gives 0.750
    assert abs(s["area_ratio"] - k["area_ratio"]) < 0.08, tag
    if tag == "map":
        # the F spans 20 x 24 texels: Cycles draws it 1.2 tall for wide, Karma's rounder highlight 1.12
        assert abs(s["aspect"] - 1.2) < 0.06 and abs(s["aspect"] - k["aspect"]) < 0.12, tag
    else:
        assert abs(s["aspect"] - k["aspect"]) < 0.08, tag
    if tag in ("poly5_aniso_rot30", "map"):
        print(f"  long axis at {s['axis']:.1f} degrees (Karma {k['axis']:.1f}), centroid at {s['offset'][0]:+.3f} {s['offset'][1]:+.3f} "
              f"of the box (Karma {k['offset'][0]:+.3f} {k['offset'][1]:+.3f})")
        assert abs((s["axis"] - k["axis"] + 90) % 180 - 90) < 4, f"{tag}: long axis"
        assert abs(s["offset"][0] - k["offset"][0]) < 0.03 and abs(s["offset"][1] - k["offset"][1]) < 0.03, f"{tag}: centroid"
    if k["phase"] is not None and tag not in ("poly5_aniso", "poly5_aniso_rot30", "map"):
        assert s["phase"] is not None, f"{tag}: no lobes"
        gap = (s["phase"] - k["phase"] + 36) % 72 - 36
        assert abs(gap) < 6, f"{tag}: lobes {gap:.1f} degrees from Karma's"
print("M06_bokeh_lens OK")
