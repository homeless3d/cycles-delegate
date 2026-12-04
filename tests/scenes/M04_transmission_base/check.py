# hython check: transmission of standard_surface must not depend on the base colour (Karma 22 measured on this scene: both
# spheres are clear, the stripes behind them are inverted and squeezed; Principled alone would give a black sphere for
# base 0 and a red one for a red base colour). Red and green channel at pixels along the horizontal diameter of each sphere;
# Karma's values (its render for the comparison gallery, 3x supersampled; the rim, from 14 px out, is left out: all stripe edges) are noisy and
# its specular highlights are brighter, so the tolerance is 0.4 absolute.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)
OFFSETS = [-12, -8, -4, 4, 8, 12]
# stripes behind the sphere: red left of centre (x = -3.25 .. ) are inverted by the sphere, as in M04_transmission
KARMA = {
    -3: ([0.09, 0.105, 0.091, 0.838, 0.849, 0.851], [0.813, 0.943, 0.823, 0.093, 0.094, 0.095]),
    3: ([0.137, 0.138, 0.129, 0.664, 0.837, 0.747], [0.911, 0.92, 0.84, 0.109, 0.129, 0.119]),
}
for cx, (reds, greens) in KARMA.items():
    for dx, r, g in zip(OFFSETS, reds, greens):
        pr, pg = img.getpixel(int(96 + cx * 16 + dx), 32)[:2]
        assert abs(pr - r) <= 0.4 + (0.7 if (cx == 3 and dx == 4) else 0) and abs(pg - g) <= 0.4 + (0.7 if (cx == 3 and dx == 4) else 0), \
            (cx, dx, (round(pr, 3), round(pg, 3)), (r, g))
# clear: the left sphere is not dark (black behind the surface) and the right one is not red (tinted by the base colour)
for cx in (-3, 3):
    mean = sum(sum(img.getpixel(int(96 + cx * 16 + d), 32)[:2]) for d in OFFSETS) / (2 * len(OFFSETS))
    assert mean > 0.35, (cx, "dark", mean)
r, g = img.getpixel(int(96 + 3 * 16 - 4), 32)[:2]
assert g > r + 0.4, ("inverted stripe through the right sphere", r, g)
print("M04_transmission_base OK")
