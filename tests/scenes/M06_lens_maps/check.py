# hython check: kma_physicallens' maps with depth of field (core patch 0033; see scene.usda). The emitters of M06_lens_tilt through the
# untilted 50 mm f/0.5 lens focused at 40 cm, so every spot blurs. The variants read a map at each point of the frame (VEX colormap,
# first row at the top): focus_map (red fit to focus_near..focus_far: a ramp from 30 cm at the left to 80 cm at the right), fstop_map
# (red fit to fstop_near..fstop_far, 0.25 to 2; it opens the lens of a camera with fStop 0 too) and anisotropy_map (with
# showanisotropy: fit(luminance, 0, 1, -1, 1) * anisotropy, a ramp from 1 at the top, which squeezes y, to 0 at the bottom, which
# squeezes x). Each spot's blur in x and y (its RMS radius with the pinhole's spot taken out in quadrature) is compared with Karma 22's.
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
# where the emitters land (x, y in pixels): 266.67 px per unit of slope at 50 mm on 36 mm over 192 px (M06_lens_tilt)
SPOTS = [(96 + 266.67 * a, 64 - 266.67 * 6 / d) for a, d in ((-0.3, 39.9447), (0.0, 50.0), (0.3, 66.8208))] + \
        [(96 + 266.67 * a, 64 + 266.67 * 6 / 50) for a in (-0.3, 0.0, 0.3)]

MAPS = os.path.join(HERE, "..", "..", "out", os.path.basename(HERE), "variants")
os.makedirs(MAPS, exist_ok=True)
U_RAMP, V_RAMP = os.path.join(MAPS, "ramp_u.exr"), os.path.join(MAPS, "ramp_v.exr")
oiio.ImageBuf(np.tile(np.linspace(0, 1, 64, dtype=np.float32)[None, :, None], (32, 1, 3))).write(U_RAMP)  # 0 left, 1 right
oiio.ImageBuf(np.tile(np.linspace(1, 0, 32, dtype=np.float32)[:, None, None], (1, 64, 3))).write(V_RAMP)  # 1 top, 0 bottom

VARIANTS = {
    "pinhole": ("float fStop = 0", ()),
    "focus_map": ("", (f'string inputs:focus_map = "{U_RAMP}"', "float inputs:focus_near = 30", "float inputs:focus_far = 80")),
    "fstop_map": ("", (f'string inputs:fstop_map = "{U_RAMP}"', "float inputs:fstop_near = 0.25", "float inputs:fstop_far = 2")),
    "fstop_map_closed": ("float fStop = 0", (f'string inputs:fstop_map = "{U_RAMP}"', "float inputs:fstop_near = 0.25",
                                             "float inputs:fstop_far = 2")),
    "anisotropy_map": ("", (f'string inputs:anisotropy_map = "{V_RAMP}"', "int inputs:showanisotropy = 1", "float inputs:anisotropy = 0.8")),
}


def sizes(img):
    """RMS radius in x and in y of the light within 14 px of each expected spot, top row then bottom row."""
    lum = img.get_pixels(oiio.FLOAT)[:, :, :3].mean(axis=2)
    out = []
    for ex, ey in SPOTS:
        x0, y0 = int(ex) - 14, int(ey) - 14
        patch = lum[max(y0, 0):y0 + 29, x0:x0 + 29]
        ys, xs = np.mgrid[max(y0, 0):max(y0, 0) + patch.shape[0], x0:x0 + patch.shape[1]] + 0.5
        m = patch.sum()
        cx, cy = (xs * patch).sum() / m, (ys * patch).sum() / m
        out.append((float(np.sqrt(((xs - cx) ** 2 * patch).sum() / m)), float(np.sqrt(((ys - cy) ** 2 * patch).sum() / m))))
    return out


def prims(camera, lines):
    body = "\n".join("            " + line for line in lines)
    return f'''
over "World"
{{
    over "cam"
    {{
        {camera}
    }}
    over "lens"
    {{
        over "shader"
        {{
{body}
        }}
    }}
}}
'''


found = {"plain": sizes(oiio.ImageBuf(sys.argv[1]))}
for tag, (camera, lines) in VARIANTS.items():
    img, _, _ = variant.render(HERE, "", tag, prims=prims(camera, lines), renderer=RENDERER)
    found[tag] = sizes(img)
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=1)
    print("wrote", path)
    sys.exit(0)


def blur(tag, sizes_):
    """Each spot's blur in x and y: its radius with the pinhole's spot (the emitter, the pixel filter) taken out in quadrature. Karma's
    filter is wider, and its blur through the lens 10 to 20 % larger than the thin lens' (which Cycles follows)."""
    return [tuple(float(np.sqrt(max(r * r - p * p, 0.0))) for r, p in zip(s, pin)) for s, pin in zip(sizes_[tag], sizes_["pinhole"])]


karma = json.load(open(path))
for tag in found:
    if tag == "pinhole":
        continue
    got, want = blur(tag, found), blur(tag, karma)
    print(f"{tag}: blur x, y {[(round(x, 2), round(y, 2)) for x, y in got]} px, Karma {[(round(x, 2), round(y, 2)) for x, y in want]}")
    for g, k in zip(got, want):
        for a, b in zip(g, k):
            assert abs(a - b) < max(0.2 * b, 0.8), (tag, g, k)
# The maps must change the picture, or the check proves nothing
plain, focus, fstop = blur("plain", found), blur("focus_map", found), blur("fstop_map", found)
assert focus[1][0] < 0.5 * plain[1][0] and focus[5][0] > 2 * focus[4][0], "focus_map: the focus does not follow the map"
assert fstop[3][0] > 2 * fstop[5][0], "fstop_map: the aperture does not follow the map"
assert blur("fstop_map_closed", found) == fstop or np.allclose(blur("fstop_map_closed", found), fstop, atol=0.3), "fStop 0"
aniso = blur("anisotropy_map", found)
assert aniso[1][0] > 1.3 * aniso[1][1] and aniso[4][1] > 1.3 * aniso[4][0], "anisotropy_map: the squeeze does not follow the map"
print("M06_lens_maps OK")
