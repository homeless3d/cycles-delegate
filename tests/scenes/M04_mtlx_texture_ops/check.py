# hython check: MaterialX image and mix against Karma (values measured on this scene); multiply
# and add against the exact result, because Karma's own multiply is darker (a colour-space
# quirk) and its add of a blue texel does not add the full 0.1.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

def near(px, want, name, rel=0.1, floor=0.04):
    assert all(abs(g - w) <= max(rel * w, floor) for g, w in zip(px[:3], want)), f"{name}: got {px[:3]}, expected {want}"

# quadrant sample points: top-left, top-right, bottom-left, bottom-right of each quad
points = [(-0.5, 0.5), (0.5, 0.5), (-0.5, -0.5), (0.5, -0.5)]
def at(quad, i):
    dx, dy = points[i]
    return img.getpixel(int(96 + (-4.5 + quad * 3 + dx) * 16), int(32 - dy * 16))

plain = [(0.8418, 0.006, 0.0025), (0.0053, 0.9829, 0.0001), (0.0072, 0.0037, 0.83), (0.8686, 0.8979, 0.0064)]
mixed = [(0.9142, 0.4964, 0.4958), (0.5158, 0.9846, 0.5142), (0.534, 0.5337, 1.0352), (0.9277, 0.999, 0.51)]
for i in range(4):
    near(at(0, i), plain[i], f"image {i}")
    near(at(1, i), tuple(0.5 * v for v in at(0, i)[:3]), f"multiply {i}")
    near(at(2, i), mixed[i], f"mix {i}")
    near(at(3, i), tuple(v + 0.1 for v in at(0, i)[:3]), f"add {i}", rel=0.08, floor=0.03)
print("M04_mtlx_texture_ops OK")
