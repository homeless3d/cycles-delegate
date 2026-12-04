# hython check: what ND_geomcolor_* reads, under a dome of 1 where the pixel is the value. Measured with Karma 22 (region means of 64 samples, within 0.06 of these, see the
# table in scene.usda): displayColor of any interpolation, white without one; `index` ignored; the float version is the first channel; readers of `displayColor` by name stay black.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)

ORANGE, BLUE, WHITE, BLACK = (0.8, 0.4, 0.1), (0.1, 0.4, 0.8), (1, 1, 1), (0, 0, 0)
EXPECTED = {
    "no colour": (-4, 2, WHITE),
    "constant": (-2, 2, ORANGE),
    "uniform": (0, 2, BLUE),
    "index 1": (4, 2, ORANGE),
    "color4": (-4, 0, ORANGE),
    "color4, no colour": (-2, 0, WHITE),
    "float": (0, 0, (0.8, 0.8, 0.8)),
    "float, no colour": (2, 0, WHITE),
    "geompropvalue displayColor, no colour": (4, 0, BLACK),
    "UsdPrimvarReader displayColor, no colour": (-4, -2, BLACK),
    "curves, no colour": (-2, -2, WHITE),
    "curves, vertex": (0, -2, (0, 1, 0)),
    "instance 0": (2, -2, BLUE),
    "instance 1": (4, -2, ORANGE),
}


def cell(x, y, half=0.4):
    cx, cy, h = int(96 + x * 16), int(64 - y * 16), int(half * 16)
    px = [img.getpixel(cx + i, cy + j) for i in range(-h, h + 1) for j in range(-h, h + 1)]
    alpha = sum(p[3] for p in px)
    assert alpha / len(px) > 0.95, f"nothing covers ({x}, {y})"
    return [sum(p[c] for p in px) / alpha for c in range(3)]


for name, (x, y, want) in EXPECTED.items():
    got = cell(x, y)
    assert all(abs(g - w) < 0.03 for g, w in zip(got, want)), f"{name}: {got}, expected {want}"
# the vertex colour runs from red at the bottom to green at the top
bottom, top = cell(2, 1.55, 0.1), cell(2, 2.45, 0.1)
assert bottom[0] > 0.7 > 0.3 > bottom[1], f"vertex, bottom: {bottom}"
assert top[1] > 0.7 > 0.3 > top[0], f"vertex, top: {top}"
print("M09_geomcolor OK")
