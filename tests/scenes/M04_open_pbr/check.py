# hython check: OpenPBR surface against Karma (values measured on this scene). Cycles' Principled
# BSDF has no coat darkening, so the coated quad is brighter than Karma's: it gets a 35 % tolerance.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 32)

KARMA = {
    "diffuse": ((24, 16), (0.802, 0.2033, 0.1036), 1.0, 0.12),
    "metal":   ((60, 16), (0.8478, 0.6594, 0.2826), 1.0, 0.12),
    "emitter": ((96, 16), (0.2436, 0.9436, 0.3436), 1.0, 0.12),
    "coated":  ((132, 16), (0.478, 0.0963, 0.0963), 1.0, 0.35),
    "half":    ((168, 16), (0.0795, 0.4374, 0.1306), 0.5, 0.12),
}
for name, ((x, y), want, alpha, rel) in KARMA.items():
    px = img.getpixel(x, y)
    assert all(abs(g - w) <= max(rel * w, 0.1 if rel > 0.2 else 0.05) for g, w in zip(px[:3], want)), \
        f"{name}: got {px[:3]}, Karma {want}"
    assert abs(px[3] - alpha) < 0.05, f"{name}: alpha {px[3]}, expected {alpha}"
print("M04_open_pbr OK")
