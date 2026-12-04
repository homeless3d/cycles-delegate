# hython check: kma_physicallens' tilt (see scene.usda). With tiltx 40 degrees the plane of focus turns about the camera's y axis:
# the top row of emitters lies on it and stays sharp, the bottom row (all at the focus distance) blurs at its ends. Each spot's size
# (the root mean square radius of its light, less the sharpest spot's) is compared with Karma 22's, and so is the untilted lens.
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
# where the emitters land (x, y in pixels): 266.67 px per unit of slope at 50 mm on 36 mm over 192 px
SPOTS = {"on": [(96 + 266.67 * a, 64 - 266.67 * 6 / d) for a, d in ((-0.3, 39.9447), (0.0, 50.0), (0.3, 66.8208))],
         "off": [(96 + 266.67 * a, 64 + 266.67 * 6 / 50) for a in (-0.3, 0.0, 0.3)]}


def sizes(img):
    """RMS radius of the light within 14 px of each expected spot, top row then bottom row."""
    lum = img.get_pixels(oiio.FLOAT)[:, :, :3].mean(axis=2)
    out = []
    for row in ("on", "off"):
        for ex, ey in SPOTS[row]:
            x0, y0 = int(ex) - 14, int(ey) - 14
            patch = lum[max(y0, 0):y0 + 29, x0:x0 + 29]
            ys, xs = np.mgrid[max(y0, 0):max(y0, 0) + patch.shape[0], x0:x0 + patch.shape[1]] + 0.5
            m = patch.sum()
            cx, cy = (xs * patch).sum() / m, (ys * patch).sum() / m
            out.append(float(np.sqrt((((xs - cx) ** 2 + (ys - cy) ** 2) * patch).sum() / m)))
    return out


found = {"tilt40": sizes(oiio.ImageBuf(sys.argv[1]))}
img, _, _ = variant.render(HERE, "", "untilted", renderer=RENDERER, prims='''
over "World"
{
    over "lens"
    {
        over "shader"
        {
            float inputs:tiltx = 0
        }
    }
}
''')
found["untilted"] = sizes(img)
path = os.path.join(HERE, "karma.json")
if RECORDING:
    json.dump(found, open(path, "w"), indent=1)
    print("wrote", path)
    sys.exit(0)


def blur(radii):
    """The blur of each spot: its radius with the image's sharpest spot (the emitter, the pixel filter) taken out in quadrature.
    Karma's filter is wider, and its blur through the lens 10 to 20 % larger than the thin lens' (which Cycles follows)."""
    return [float(np.sqrt(max(r * r - min(radii) ** 2, 0.0))) for r in radii]


karma = json.load(open(path))
for tag, got in found.items():
    want = karma[tag]
    print(f"{tag}: spot radii {[round(r, 2) for r in got]} px, Karma {[round(r, 2) for r in want]}; "
          f"blur {[round(b, 2) for b in blur(got)]}, Karma {[round(b, 2) for b in blur(want)]}")
    for b, k in zip(blur(got), blur(want)):
        assert abs(b - k) < max(0.2 * k, 0.8), tag
t = found["tilt40"]
assert max(t[:3]) < 1.5 and min(t[3], t[5]) > 3 * t[4], "tilt: the plane of focus did not turn"
print("M06_lens_tilt OK")
