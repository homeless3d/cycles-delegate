# hython check: MaterialX standard_surface variations against Karma. The expected values were
# measured with Karma (BRAY_HdKarma, Houdini 21) on this scene; Cycles' Principled BSDF is not the
# same model, so the tolerance is 12 % (sheen, which differs most, gets 0.09 absolute).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 32)

KARMA = {
    "diffuse": ((12, 16), (0.8471, 0.2118, 0.1059), 1.0),
    "metal":   ((36, 16), (0.9791, 0.7636, 0.3307), 1.0),
    "glossy":  ((60, 16), (0.2112, 0.4116, 0.8123), 1.0),
    "emitter": ((84, 16), (0.2423, 0.9423, 0.3423), 1.0),
    "coated":  ((108, 16), (0.6873, 0.1832, 0.1832), 1.0),
    "sheen":   ((132, 16), (0.4007, 0.4007, 0.676), 1.0),
    "half":    ((156, 16), (0.0494, 0.3855, 0.0974), 0.5),
    "rough":   ((180, 16), (0.4682, 0.4682, 0.4682), 1.0),
}
for name, ((x, y), want, alpha) in KARMA.items():
    px = img.getpixel(x, y)
    tol = [0.09 if name == "sheen" else max(0.12 * w, 0.05) for w in want]
    assert all(abs(g - w) <= t for g, w, t in zip(px[:3], want, tol)), f"{name}: got {px[:3]}, Karma {want}"
    assert abs(px[3] - alpha) < 0.05, f"{name}: alpha {px[3]}, expected {alpha}"
print("M04_standard_surface OK")
