# hython check: no seam at a UDIM tile border. The middle row, columns 40..100 (u 0.906..1.141): all black, as Karma
# renders it. A repeated tile gave 0.2 at column 64 (the border), fading to 0 at column 80.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (128, 32)
row = [img.getpixel(x, 16)[0] for x in range(40, 100)]
assert img.getpixel(64, 16)[3] > 0.99, "the strip covers the image"
worst = max(row)
assert worst < 0.02, f"a seam at the tile border: {worst:.3f} at column {40 + row.index(worst)}, expected black"
print("M04_udim_tile_edge OK")
