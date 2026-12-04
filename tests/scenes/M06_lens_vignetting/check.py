# hython check: kma_physicallens' vignetting on every projection (core patch 0033; see scene.usda). lens.h darkens a camera ray by
# cos^4(atan(vignetting * r / I.z)), I its direction in the lens's space before it leaves the lens: on a perspective lens the angle
# to the axis, on the polar lenses too (polar_equidistant, polar_orthographic...), and on `polar` (latitude-longitude) and
# `cylindrical` the angle to the view axis as well, whose image's centre looks sideways or backwards. Inside a uniform emissive
# sphere, each projection's image with vignetting 1.5 over the one with none, in 16 pixel blocks, is compared with Karma 22's.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
PROJECTIONS = ("perspective", "polar_equidistant", "polar_orthographic", "polar_equisolid", "polar", "cylindrical")


def lens(projection, vignetting):
    return f'''
over "World"
{{
    over "lens"
    {{
        over "shader"
        {{
            string inputs:lens_projection = "{projection}"
            float inputs:vignetting = {vignetting}
        }}
    }}
}}
'''


def blocks(img):
    lum = img.get_pixels(oiio.FLOAT)[:, :, :3].mean(axis=2)
    return lum.reshape(8, 16, 12, 16).mean(axis=(1, 3))


found = {}
for projection in PROJECTIONS:
    lit = blocks(variant.render(HERE, "", f"{projection}_lit", prims=lens(projection, 0), renderer=RENDERER)[0])
    dark = blocks(variant.render(HERE, "", f"{projection}_dark", prims=lens(projection, 1.5), renderer=RENDERER)[0])
    found[projection] = (dark / np.maximum(lit, 1e-6)).tolist()
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
for projection in PROJECTIONS:
    got, want = np.array(found[projection]), np.array(karma[projection])
    worst = float(np.abs(got - want).max())
    print(f"{projection}: vignetted over plain in 16 px blocks from {got.min():.2f} to {got.max():.2f}, "
          f"largest difference from Karma 22's {worst:.3f}")
    assert worst < 0.05, projection
    assert got.min() < 0.5, f"{projection}: no vignetting"
print("M06_lens_vignetting OK")
