# hython check: where each plane went. Undisplaced the left plane is centred on pixel (28.8, 24) and the right one on
# (67.2, 24); tangent-space vector displacement moves the left one 6 px up (along u) and the right one 6 px left (along v).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
w, h = img.spec().width, img.spec().height
assert (w, h) == (96, 48)


def centre(x0, x1):
    xs = ys = n = 0.0
    for y in range(h):
        for x in range(x0, x1):
            a = img.getpixel(x, y)[3]
            xs, ys, n = xs + a * (x + 0.5), ys + a * (y + 0.5), n + a
    assert n > 200, ("the plane is there", x0, n)
    return xs / n, ys / n, n


lx, ly, ln = centre(0, 48)
rx, ry, rn = centre(48, 96)
print(f"left ({lx:.1f}, {ly:.1f}) right ({rx:.1f}, {ry:.1f})")
assert abs(lx - 28.8) < 1.5 and abs(ly - 18) < 1.5, f"(1, 0, 0) moves the left plane along u, up to (28.8, 18): ({lx:.1f}, {ly:.1f})"
assert abs(rx - 61.2) < 1.5 and abs(ry - 24) < 1.5, f"(0, 1, 0) moves the right plane along v, left to (61.2, 24): ({rx:.1f}, {ry:.1f})"
print("M04_displacement_vector OK")
