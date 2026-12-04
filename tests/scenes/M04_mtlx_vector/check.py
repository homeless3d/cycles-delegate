# hython check: colour variants of the MaterialX math nodes against the analytic value of each channel
# (plain and FA variants). Each quad shows its result as a diffuse base colour under a dome of 1, so
# pixel = value. Not Karma's values: its own multiply is darker (see M04_mtlx_texture_ops).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (224, 128)
WANT = [
    ("multiply", (0.1200, 0.1250, 0.3200)),
    ("multiplyFA", (0.1000, 0.2500, 0.4000)),
    ("add", (0.3000, 0.7000, 0.8500)),
    ("addFA", (0.3000, 0.6000, 0.9000)),
    ("subtract", (0.1000, 0.3000, 0.5000)),
    ("subtractFA", (0.1000, 0.4000, 0.7000)),
    ("divide", (0.1000, 0.1250, 0.4000)),
    ("divideFA", (0.1000, 0.2500, 0.4000)),
    ("min", (0.2000, 0.2500, 0.4000)),
    ("minFA", (0.2000, 0.4000, 0.4000)),
    ("max", (0.6000, 0.5000, 0.8000)),
    ("maxFA", (0.4000, 0.5000, 0.8000)),
    ("modulo", (0.7500, 0.5000, 0.2500)),
    ("moduloFA", (0.7500, 0.5000, 0.7500)),
    ("absval", (0.2500, 0.5000, 0.7500)),
    ("floor", (1.0000, 0.0000, 0.0000)),
    ("ceil", (1.0000, 0.0000, 1.0000)),
    ("power", (0.0400, 0.1250, 0.8944)),
    ("powerFA", (0.0400, 0.2500, 0.6400)),
    ("invert", (0.8000, 0.5000, 0.2000)),
    ("invertFA", (0.8000, 0.5000, 0.2000)),
    ("clamp", (0.3000, 0.5000, 0.6000)),
    ("clampFA", (0.3000, 0.5000, 0.6000)),
    ("smoothstep", (0.1040, 0.5000, 0.8960)),
    ("smoothstepFA", (0.1040, 0.5000, 0.8960)),
    ("remap", (0.6000, 0.7500, 0.9000)),
    ("remapFA", (0.6000, 0.7500, 0.9000)),
    ("constant", (0.2000, 0.5000, 0.8000)),
]
for i, (name, want) in enumerate(WANT):
    px = img.getpixel(16 + (i % 7) * 32, 16 + (i // 7) * 32)[:3]
    assert all(abs(g - w) <= max(0.03 * w, 0.015) for g, w in zip(px, want)), f"{name}: got {px}, expected {want}"
print("M04_mtlx_vector OK")
