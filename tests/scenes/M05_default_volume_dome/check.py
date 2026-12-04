# hython check: brightness of the default volume (no volume material) under a white dome of 1, the six slabs of
# M05_default_volume (thickness 0.019 ... 1.52, top row). Karma 22 (measured 2026-11-08, red channel mean over 9 x 11 pixels)
# gives 0.285 and 0.378 on the two thickest slabs; the thin ones are not comparable (Karma's alpha is quantised to 1/4 and the
# values are not monotonic: 0.236 0.219 0.199 0.343 ...). The former albedo 0.5 with 7 volume bounces gave 0.186 / 0.235; Karma lights volumes by direct light only (volume limit 0), and a white medium with 0 volume bounces (the defaults now) gives 0.27 / 0.335.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (96, 64)
values = []
for i in range(6):
    cx = 48 + 8 * (-5 + 2 * i)
    pix = [img.getpixel(x, y)[0] for y in range(11, 22) for x in range(cx - 4, cx + 5)]
    values.append(sum(pix) / len(pix))
assert all(a < b for a, b in zip(values, values[1:])), values  # thicker slab, more light
for got, want in ((values[4], 0.285), (values[5], 0.378)):
    assert abs(got - want) <= 0.2 * want, (values, want)
print("M05_default_volume_dome OK")
