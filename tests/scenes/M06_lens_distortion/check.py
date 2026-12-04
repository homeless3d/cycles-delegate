# hython check: where kma_physicallens puts a grid of small emitters (see scene.usda), against Karma 22. The scene is the plain lens; the
# check renders the lens with shift (on a metre and a centimetre stage: shift is in scene units), OpenCV's radial and tangential
# distortion, quadratic and cubic curvature, a curvature map (core patch 0033: (2 luminance - 1) * curvature, a ramp from 0 at the left
# to 1 at the right) and the polar_orthographic projection (also shifted). (An orthographic camera through the
# lens renders black in Karma 22: lens.h's orthowidth stays 0, every ray leaves from one point.) Karma's lens.h (lens coordinates x
# and y in -1..1 over the frame) fits its own images within 0.25 px rms; each emitter's centroid is compared with Karma's.
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
RAMP = os.path.join(HERE, "..", "..", "out", os.path.basename(HERE), "variants", "ramp_u.exr")
os.makedirs(os.path.dirname(RAMP), exist_ok=True)
oiio.ImageBuf(np.tile(np.linspace(0, 1, 64, dtype=np.float32)[None, :, None], (32, 1, 3))).write(RAMP)

VARIANTS = {
    "shift": ("float inputs:shiftx = 0.1", "float inputs:shifty = -0.05"),
    "shift_cm": ("float inputs:shiftx = 0.1", "float inputs:shifty = -0.05"),
    "opencv_radial": ("int inputs:opencv_enabled = 1", "float inputs:opencv_k1 = 0.2", "float inputs:opencv_k2 = 0.1",
                      "float inputs:opencv_k4 = 0.05"),
    "opencv_tangential": ("int inputs:opencv_enabled = 1", "float inputs:opencv_p1 = 0.03", "float inputs:opencv_p2 = -0.04"),
    "curvature_quadratic": ('string inputs:curv_type = "quadratic"', "float inputs:curvature = 0.1"),
    "curvature_cubic": ('string inputs:curv_type = "cubic"', "float inputs:curvature = -0.1"),
    "curvature_map": ('string inputs:curv_type = "map"', f'string inputs:curv_map = "{RAMP}"', "float inputs:curvature = 0.2"),
    "polar_orthographic": ('string inputs:lens_projection = "polar_orthographic"',),
    "polar_orthographic_shift": ('string inputs:lens_projection = "polar_orthographic"', "float inputs:shiftx = 0.2"),
}


def centroids(img):
    """Centroid (x, y) of each emitter: connected pixels brighter than 0.02 (with more light than a speck), away from the frame's edge."""
    lum = img.get_pixels(oiio.FLOAT)[:, :, :3].mean(axis=2)
    h, w = lum.shape
    seen = np.zeros(lum.shape, bool)
    out = []
    for y, x in zip(*np.nonzero(lum > 0.02)):
        if seen[y, x]:
            continue
        stack, pts = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < h and 0 <= nx < w and not seen[ny, nx] and lum[ny, nx] > 0.02:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        ys, xs = np.array(pts).T
        wts = lum[ys, xs]
        if ys.min() > 0 and xs.min() > 0 and ys.max() < h - 1 and xs.max() < w - 1 and wts.sum() > 2:
            out.append((float((xs * wts).sum() / wts.sum() + 0.5), float((ys * wts).sum() / wts.sum() + 0.5)))
    return sorted(out, key=lambda c: (round(c[1] / 4), c[0]))


def lens(lines):
    body = "\n".join("            " + line for line in lines)
    return f'''
over "World"
{{
    over "lens"
    {{
        over "shader"
        {{
{body}
        }}
    }}
}}
'''


found = {"plain": centroids(oiio.ImageBuf(sys.argv[1]))}
for tag, lines in VARIANTS.items():
    img, _, _ = variant.render(HERE, "", tag, prims=lens(lines), renderer=RENDERER,
                               meta="metersPerUnit = 0.01" if tag.endswith("_cm") else "")
    found[tag] = centroids(img)
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
for tag, points in found.items():
    want = karma[tag]
    assert len(points) == len(want), f"{tag}: {len(points)} emitters, Karma {len(want)}"
    gaps = [min(math.hypot(x - kx, y - ky) for x, y in points) for kx, ky in want]
    print(f"{tag}: {len(want)} emitters, {np.mean(gaps):.2f} px from Karma's on average, at most {max(gaps):.2f}")
    assert np.mean(gaps) < 0.4 and max(gaps) < 1.0, tag
print("M06_lens_distortion OK")
