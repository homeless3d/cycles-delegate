# hython check: MaterialX float math nodes. Each quad shows its result as a grey (dome 1, diffuse), so
# the pixel must equal the analytic value. 16 px/unit, quads at x = -4..4 step 2, y = +1 / -1.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (160, 64)
names = ['absval', 'ceil', 'max', 'modulo', 'invert', 'clamp', 'smoothstep', 'remap', 'power', 'constant']
want = [0.4, 1.0, 0.7, 0.4, 0.75, 0.6, 0.15625, 0.4, 0.25, 0.35]
for i, (name, value) in enumerate(zip(names, want)):
    x, y = -4 + (i % 5) * 2, 1 - (i // 5) * 2
    px = img.getpixel(int(80 + x * 16), int(32 - y * 16))[:3]
    assert all(abs(c - value) <= max(0.03 * value, 0.01) for c in px), f"{name}: got {px}, expected {value}"
print("M04_mtlx_math OK")
