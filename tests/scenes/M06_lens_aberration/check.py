# hython check: kma_physicallens' chromatic aberration (core patch 0033; see scene.usda). Each camera ray takes a wavelength from 380 to
# 780 nm, is weighted by its colour (the CIE 1964 observer in Rec. 709, white on average) and refracts through the image plane with
# the index 1 + aberration * aramp(wavelength) (lens.h: VEX's refract, then back to z = -1): red bends more than blue with the default
# ramp, so a white emitter off the axis gets a red fringe outwards and a blue one inwards. Per emitter, the centroid of red and of blue
# minus that of green, along the direction from the centre of the frame, is compared with Karma 22's, averaged over the outer columns
# (Karma's image has one wavelength per pixel whatever the samples, so a single emitter is noisy): the default ramp, a reversed ramp,
# and with quadratic curvature (its normal tilts the refraction). A white card through the lens must stay white.
# How Karma does it (its lens code is lens.h; measured, deterministic): a pixel of
# Karma's image shows ONE wavelength whatever the samples, and which one changes with the sample count, so Karma does not average
# its samples' spectral weights; with one sample per pixel, the pixel's wavelength (read from its colour) and its geometry obey
# lens.h exactly. The check records, from a 1-sample Karma render of a bright edge in front of a dim card, the column where the edge
# falls for each wavelength band, and verifies it against lens.h's refraction (within 1 px): that is the model the delegate runs,
# integrated over the spectrum per sample. The small emitters' fringes in Karma are then set by which wavelength each pixel shows
# (a blue fringe under a pixel wide comes out 0.6 px wider at aberration 0.05, and a different width with another sample count);
# that choice is inside Karma's sample accumulation, not in the lens, and gives an image that does not converge: not copied.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

CIE1964 = np.array([
    [0.000159952, 0.000017364, 0.000704776],
    [0.00066244, 0.00007156, 0.0029278],
    [0.0023616, 0.0002534, 0.0104822],
    [0.0072423, 0.0007685, 0.032344],
    [0.0191097, 0.0020044, 0.0860109],
    [0.0434, 0.004509, 0.19712],
    [0.084736, 0.008756, 0.389366],
    [0.140638, 0.014456, 0.65676],
    [0.204492, 0.021391, 0.972542],
    [0.264737, 0.029497, 1.2825],
    [0.314679, 0.038676, 1.55348],
    [0.357719, 0.049602, 1.7985],
    [0.383734, 0.062077, 1.96728],
    [0.386726, 0.074704, 2.0273],
    [0.370702, 0.089456, 1.9948],
    [0.342957, 0.106256, 1.9007],
    [0.302273, 0.128201, 1.74537],
    [0.254085, 0.152761, 1.5549],
    [0.195618, 0.18519, 1.31756],
    [0.132349, 0.21994, 1.0302],
    [0.080507, 0.253589, 0.772125],
    [0.041072, 0.297665, 0.57006],
    [0.016172, 0.339133, 0.415254],
    [0.005132, 0.395379, 0.302356],
    [0.003816, 0.460777, 0.218502],
    [0.015444, 0.53136, 0.159249],
    [0.037465, 0.606741, 0.112044],
    [0.071358, 0.68566, 0.082248],
    [0.117749, 0.761757, 0.060709],
    [0.172953, 0.82333, 0.04305],
    [0.236491, 0.875211, 0.030451],
    [0.304213, 0.92381, 0.020584],
    [0.376772, 0.961988, 0.013676],
    [0.451584, 0.9822, 0.007918],
    [0.529826, 0.991761, 0.003988],
    [0.616053, 0.99911, 0.001091],
    [0.705224, 0.99734, 0.],
    [0.793832, 0.98238, 0.],
    [0.878655, 0.955552, 0.],
    [0.951162, 0.915175, 0.],
    [1.01416, 0.868934, 0.],
    [1.0743, 0.825623, 0.],
    [1.11852, 0.777405, 0.],
    [1.1343, 0.720353, 0.],
    [1.12399, 0.658341, 0.],
    [1.0891, 0.593878, 0.],
    [1.03048, 0.527963, 0.],
    [0.95074, 0.461834, 0.],
    [0.856297, 0.398057, 0.],
    [0.75493, 0.339554, 0.],
    [0.647467, 0.283493, 0.],
    [0.53511, 0.228254, 0.],
    [0.431567, 0.179828, 0.],
    [0.34369, 0.140211, 0.],
    [0.268329, 0.107633, 0.],
    [0.2043, 0.081187, 0.],
    [0.152568, 0.060281, 0.],
    [0.11221, 0.044096, 0.],
    [0.0812606, 0.0318004, 0.],
    [0.05793, 0.0226017, 0.],
    [0.0408508, 0.0159051, 0.],
    [0.028623, 0.0111303, 0.],
    [0.0199413, 0.0077488, 0.],
    [0.013842, 0.0053751, 0.],
    [0.00957688, 0.00371774, 0.],
    [0.0066052, 0.00256456, 0.],
    [0.00455263, 0.00176847, 0.],
    [0.0031447, 0.00122239, 0.],
    [0.00217496, 0.00084619, 0.],
    [0.0015057, 0.00058644, 0.],
    [0.00104476, 0.00040741, 0.],
    [0.00072745, 0.000284041, 0.],
    [0.000508258, 0.00019873, 0.],
    [0.00035638, 0.00013955, 0.],
    [0.000250969, 0.000098428, 0.],
    [0.00017773, 0.000069819, 0.],
    [0.00012639, 0.000049737, 0.],
    [0.000090151, 0.0000355405, 0.],
    [0.0000645258, 0.000025486, 0.],
    [0.000046339, 0.0000183384, 0.],
    [0.0000334117, 0.000013249, 0.],
])
RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")
RECORDING = RENDERER != "HdHouCyclesPlugin"
W, H = 192, 128

VARIANTS = {
    "none": ("float inputs:aberration = 0",),
    "strong": ("float inputs:aberration = 0.2",),
    "reversed": ("float[] inputs:aramp_the_key_values = [1, 0]",),
    "curvature": ('string inputs:curv_type = "quadratic"', "float inputs:curvature = 0.1"),
}


CARD = '''
    def Mesh "card" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/glow>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-40, -30, -30), (40, -30, -30), (40, 30, -30), (-40, 30, -30)]
        uniform token subdivisionScheme = "none"
    }'''


def lens(lines, card=False):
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
    }}{CARD if card else ""}
}}
'''


def emitters(pixels):
    """Green centroids of the emitters of the plain lens: connected pixels brighter than 0.05."""
    lum = pixels[:, :, 1]
    seen = np.zeros(lum.shape, bool)
    out = []
    for y, x in zip(*np.nonzero(lum > 0.05)):
        if seen[y, x]:
            continue
        stack, pts = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < H and 0 <= nx < W and not seen[ny, nx] and lum[ny, nx] > 0.05:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        ys, xs = np.array(pts).T
        if len(ys) > 2:
            wts = lum[ys, xs]
            out.append(((xs * wts).sum() / wts.sum() + 0.5, (ys * wts).sum() / wts.sum() + 0.5))
    return out


def fringes(pixels, centres):
    """Per emitter: red and blue centroids minus green, along the direction from the frame's centre, in a 13 px window."""
    out = []
    for cx, cy in centres:
        x0, y0 = int(cx) - 6, int(cy) - 6
        if x0 < 0 or y0 < 0 or x0 + 13 > W or y0 + 13 > H:
            continue
        patch = pixels[y0:y0 + 13, x0:x0 + 13, :3]
        ys, xs = np.mgrid[y0:y0 + 13, x0:x0 + 13] + 0.5
        c = [((xs * patch[..., k]).sum() / patch[..., k].sum(), (ys * patch[..., k]).sum() / patch[..., k].sum()) for k in range(3)]
        radial = np.array([cx - W / 2, cy - H / 2])
        if np.hypot(*radial) < 40:
            continue  # near the axis the fringe is too small to measure
        radial /= np.hypot(*radial)
        out.append([float(np.dot(np.subtract(c[0], c[1]), radial)), float(np.dot(np.subtract(c[2], c[1]), radial))])
    return out


plain = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
images = {"aberration": plain}
for tag, lines in VARIANTS.items():
    images[tag] = variant.render(HERE, "", tag, prims=lens(lines), renderer=RENDERER)[0].get_pixels(oiio.FLOAT)
# the emitters' green centroids in each image itself (curvature moves them)
found = {tag: fringes(img, emitters(img)) for tag, img in images.items() if tag != "none"}
# a white card filling the frame: the colour of a random wavelength is white on average
card = variant.render(HERE, "", "card", prims=lens((), True), renderer=RENDERER)[0].get_pixels(oiio.FLOAT)
found["light"] = [float(c) for c in card[:, :, :3].mean(axis=(0, 1))]


def band_edges(pixels):
    """Per wavelength band, the column where a 1-sample image of the edge (bright card 1, dim card 0.2 behind) turns dim."""
    lam = np.linspace(380, 780, 401)
    xyz = np.stack([np.interp(lam, np.linspace(380, 780, 81), CIE1964[:, c]) for c in range(3)], axis=1)
    rgb = np.maximum(xyz @ np.array([[3.2406, -0.9689, 0.0557], [-1.5372, 1.8758, -0.2040], [-0.4986, 0.0415, 1.0570]]), 0)
    rgb /= rgb.mean(axis=0)  # white on average, as the lens's colours
    unit = rgb / np.maximum(np.linalg.norm(rgb, axis=1, keepdims=True), 1e-9)
    p = pixels[8:120, 140:190, :3]
    cols = np.tile(np.arange(140, 190), (112, 1)).reshape(-1)
    q = p.reshape(-1, 3)
    n = np.linalg.norm(q, axis=1)
    ok = n > 0.02
    best = (q[ok] / n[ok, None]) @ unit.T
    li = best.argmax(1)
    k = n[ok] / np.linalg.norm(rgb[li], axis=1)
    lit, wl, c = k > 0.5, lam[li], cols[ok]
    out = []
    for lo in range(390, 600, 30):  # past 600 nm the colour is pure red: the wavelength is not told apart
        m = (wl >= lo) & (wl < lo + 30)
        if m.sum() < 50:
            continue
        # the lit pixels are those whose index is below the edge: the best boundary between two pixel indices, its middle
        edge = max((np.mean((c[m] < e) == lit[m]), e) for e in np.arange(140.5, 190, 1.0))[1] - 0.5
        out.append([float(np.median(wl[m])), float(edge)])
    return out


def lens_h_edge(lam, aberration=0.2):
    """Where lens.h puts the edge (tan 0.5 seen through the 25 mm lens) for a wavelength: VEX refract on z = -1, eta = 1 + a ran."""
    eta = 1 + aberration * (lam - 380) / 400
    s = 0.5 / np.sqrt(1.25) * eta
    return 96 * (s / np.sqrt(1 - s * s) / 0.72 + 1) - 0.5


EDGE = '''
over "World"
{''' + "".join(f'''
    over "s{i}{j}" (active = false)
    {{
    }}''' for i in range(5) for j in range(5)) + '''
    over "lens"
    {
        over "shader"
        {
            float inputs:aberration = 0.2
        }
    }
    def Mesh "edge" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/glow>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-20, -20, -5), (2.5, -20, -5), (2.5, 20, -5), (-20, 20, -5)]
        uniform token subdivisionScheme = "none"
    }
    def Mesh "back" (prepend apiSchemas = ["MaterialBindingAPI"])
    {
        rel material:binding = </World/dim>
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-200, -200, -30), (200, -200, -30), (200, 200, -30), (-200, 200, -30)]
        uniform token subdivisionScheme = "none"
    }
    def Material "dim"
    {
        token outputs:surface.connect = </World/dim/surf.outputs:surface>
        def Shader "surf"
        {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = (0, 0, 0)
            color3f inputs:emissiveColor = (0.2, 0.2, 0.2)
            token outputs:surface
        }
    }
}
'''
path = os.path.join(HERE, "karma.json")
if RECORDING:
    one = "int karma:global:samplesperpixel = 1\nint karma:global:pathtracedsamples = 1"
    found["edge_bands"] = band_edges(variant.render(HERE, one, "edge_1spp", prims=EDGE, renderer=RENDERER)[0].get_pixels(oiio.FLOAT))
    json.dump(found, open(path, "w"), indent=0)
    print("wrote", path)
    sys.exit(0)

karma = json.load(open(path))
worst = {}
for tag in ("aberration", "strong", "reversed", "curvature"):
    got, want = np.nanmean(found[tag], axis=0), np.nanmean(karma[tag], axis=0)
    print(f"{tag}: {len(found[tag])} emitters; red - green {got[0]:+.2f} px, blue - green {got[1]:+.2f} px outwards; "
          f"Karma {want[0]:+.2f}, {want[1]:+.2f}")
    worst[tag] = np.abs(got - want)
# Karma's blue fringe at aberration 0.05 is 0.6 px wider than the refraction gives (-1.6 px with three random seeds, where 0.2 gives
# -3.5 px, the same as here): the fringe is under a pixel, and Karma colours each pixel with one of its samples' wavelengths (see the
# top), which sets the small emitters' fringes; the refraction itself is lens.h's (the edge per wavelength below). The rest is within
# 0.4 px
for tag, w in worst.items():
    assert w.max() < 0.7, tag
for lam, edge in karma["edge_bands"]:
    print(f"Karma 22 at one sample per pixel: {lam:.0f} nm, edge at column {edge:.1f}; lens.h {lens_h_edge(lam):.1f}")
    assert abs(edge - lens_h_edge(lam)) <= 1.0, lam
assert len(karma["edge_bands"]) >= 5
light = found["light"]
print(f"a white card through the lens: {np.round(light, 3).tolist()} (Karma {np.round(karma['light'], 3).tolist()}, one wavelength per pixel)")
assert max(light) - min(light) < 0.01 * np.mean(light) and abs(np.mean(light) - 1.087) < 0.02  # the card's emission and the emitters'
# The ramp must turn the fringes round, or the check proves nothing
a, r = np.mean(found["aberration"], axis=0), np.mean(found["reversed"], axis=0)
assert a[0] > 0.3 and a[1] < -0.3 and r[0] < -0.3 and r[1] > 0.3, (a, r)
print("M06_lens_aberration OK")
