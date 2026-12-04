# hython check: kma_physicallens' weight of a camera ray (core patch 0033; see scene.usda): lens_addtint * addtint * intensity *
# 2^(lens_exposure + exposure), vignetting (cos^4 of the angle to the axis, scaled by vignetting: lens.h) and tint_map (with
# showtintmap: the map's colour, first row at the top). Each variant's image over the plain one, in 16 pixel blocks, is compared with
# Karma 22's ratio; without the card the alpha must not see the tint (Karma's does not).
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

MAPS = os.path.join(HERE, "..", "..", "out", os.path.basename(HERE), "variants")
os.makedirs(MAPS, exist_ok=True)
QUAD = os.path.join(MAPS, "quad.exr")  # a 48 x 32 map: its top left quarter white, top right without red, the rest a quarter
quad = np.full((32, 48, 3), 0.25, np.float32)
quad[:16, :24] = 1.0
quad[:16, 24:, 0] = 0.0
oiio.ImageBuf(quad).write(QUAD)

VARIANTS = {
    "exposure": ("float inputs:lens_exposure = 1", "float inputs:exposure = 0.5"),
    "intensity": ("float inputs:intensity = 0.5",),
    "tint": ("color3f inputs:lens_addtint = (1, 0.5, 0.25)", "color3f inputs:addtint = (0.5, 1, 1)"),
    "vignetting": ("float inputs:vignetting = 1",),
    "tint_map": ("int inputs:showtintmap = 1", f'string inputs:tint_map = "{QUAD}"'),
    "tint_map_hidden": (f'string inputs:tint_map = "{QUAD}"',),
}


def lens(lines, card=True):
    body = "\n".join("            " + line for line in lines)
    off = "" if card else '''
    over "card" (active = false)
    {
    }'''
    return f'''
over "World"
{{
    over "lens"
    {{
        over "shader"
        {{
{body}
        }}
    }}{off}
}}
'''


def blocks(img):
    p = img.get_pixels(oiio.FLOAT)
    return p[:, :, :3].reshape(8, 16, 12, 16, 3).sum(axis=(1, 3)), float(p[:, :, 3].sum())


plain, _ = blocks(oiio.ImageBuf(sys.argv[1]))
found = {}
for tag, lines in VARIANTS.items():
    img, _, _ = variant.render(HERE, "", tag, prims=lens(lines), renderer=RENDERER)
    found[tag] = (blocks(img)[0] / plain).tolist()
lit, lit_alpha = blocks(variant.render(HERE, "", "bare_exposure", prims=lens(("float inputs:lens_exposure = 2",), False),
                                       renderer=RENDERER)[0])
bare, bare_alpha = blocks(variant.render(HERE, "", "bare", prims=lens((), False), renderer=RENDERER)[0])
found["bare_exposure"] = [float(lit.sum() / bare.sum()), lit_alpha / bare_alpha]
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
for tag in VARIANTS:
    got, want = np.array(found[tag]), np.array(karma[tag])
    # Karma's own ratio varies by 3 % between renders (its emitters' noise), and its tint map is filtered a little wider
    worst = float((np.abs(got - want) / (0.04 + 0.03 * want)).max())
    print(f"{tag}: image over the plain one in 16 px blocks, largest difference from Karma's {worst:.2f} of the tolerance "
          f"(red, green, blue at the corners {np.round(got[0, 0], 2).tolist()} {np.round(got[-1, -1], 2).tolist()}, "
          f"Karma {np.round(want[0, 0], 2).tolist()} {np.round(want[-1, -1], 2).tolist()})")
    assert worst < 1, tag
light, alpha = found["bare_exposure"]
print(f"without the card, exposure 2: light x {light:.3f} (Karma {karma['bare_exposure'][0]:.3f}), alpha x {alpha:.3f} (Karma {karma['bare_exposure'][1]:.3f})")
assert abs(light - 4) < 0.05 and abs(alpha - 1) < 0.01
# The variants must change the picture, or the check proves nothing
assert abs(found["exposure"][0][0][0] - 2 ** 1.5) < 0.05 and abs(found["tint_map_hidden"][0][0][0] - 1) < 0.01
print("M06_lens_tint OK")
