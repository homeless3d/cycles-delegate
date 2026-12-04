# hython check: texture quadrants. pixel = texel * 0.5 under ambient light. 16 px/unit.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def at(cx, dx, dy):
    return img.getpixel(int(96 + (cx + dx) * 16), int(32 - dy * 16))[:3]

def dominant(px):
    r, g, b = px
    if r > 0.3 and g > 0.3 and b < 0.1:
        return "yellow"
    return "red" if r > 0.3 and g < 0.1 else "green" if g > 0.3 and r < 0.1 else \
           "blue" if b > 0.3 and r < 0.1 else f"?{px}"

for cx, expected in ((-3, {(-0.5, 0.5): "red", (0.5, 0.5): "green", (-0.5, -0.5): "blue", (0.5, -0.5): "yellow"}),
                     (3, {(-0.5, 0.5): "green", (0.5, 0.5): "red", (-0.5, -0.5): "yellow", (0.5, -0.5): "blue"})):
    for (dx, dy), want in expected.items():
        got = dominant(at(cx, dx, dy))
        assert got == want, f"quad at {cx}, offset ({dx}, {dy}): {got}, expected {want}"
print("M04_uv_texture OK")
