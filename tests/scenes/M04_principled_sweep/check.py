# hython check: coat, sheen, subsurface, specular and metal of standard_surface (base red 0.8 0.2 0.2, specular 0 unless varied)
# against Karma 22 (measured 2026-11-08): mean red and green over the disc of each sphere relative to the plain diffuse sphere
# of the same render (the absolute level differs between the renderers by the distant light's calibration: diffuse red 0.475 in
# Karma, 0.568 in Cycles). Cycles' Principled BSDF follows Karma within 0.07 on every effect; the largest differences are the
# coat darkening (green 0.77 in Karma, 0.82 in Cycles) and the subsurface lift of the red (1.14 against 1.07). Karma's
# sheen 0.5 and the orange sheen (blue channel 0.079, red 1.09) are not monotonic in Karma and are left out.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (240, 80)
NAMES = ["diffuse", "coat1", "coat05", "coat1r", "coatcol", "sheen1", "sheen05", "sheencol", "sss1", "sss05", "spec", "metal"]
# (red, green) over the disc / the diffuse sphere's, Karma 22
KARMA = {"coat1": (0.924, 0.768), "coat05": (0.962, 0.794), "coat1r": (0.949, 0.768), "coatcol": (0.929, 0.781),
         "sheen1": (0.956, 0.690), "sss1": (1.139, 0.781), "sss05": (0.985, 0.690), "spec": (1.053, 0.723),
         "metal": (0.977, 0.897)}


def disc(i):
    cx, cy = 20 + 40 * (i % 6), 20 + 40 * (i // 6)
    pix = [img.getpixel(x, y)[:3] for y in range(cy - 10, cy + 10) for x in range(cx - 10, cx + 10)
           if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 < 100]
    return [sum(p[c] for p in pix) / len(pix) for c in range(3)]


base = disc(0)
for name, (red, green) in KARMA.items():
    got = disc(NAMES.index(name))
    r, g = got[0] / base[0], got[1] / base[1]
    assert abs(r - red) <= 0.08 and abs(g - green) <= 0.08, (name, round(r, 3), round(g, 3), (red, green))
print("M04_principled_sweep OK")
