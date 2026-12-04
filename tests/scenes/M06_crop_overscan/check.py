# hython check: crop window. The render setting dataWindowNDC = (0.5, 0.5, 1, 1) on a 192x96 frame
# keeps the upper right quarter. husk hands the delegate only a 96x48 buffer and the projection of
# the whole frame, so the delegate has to place that buffer itself. Karma H21 writes the same
# layout (data window 96x48 at (96, 0) of a 192x96 display window).
# Ortho camera, 16 px per unit, x = 0 at px 96, y = 0 at row 48. The 2x2 square at x 1..3, y 0..2
# covers px 112..144, rows 16..48; nothing else is inside the crop.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
spec = img.spec()
assert (spec.x, spec.y, spec.width, spec.height) == (96, 0, 96, 48), (spec.x, spec.y, spec.width, spec.height)
assert (spec.full_width, spec.full_height) == (192, 96), "the display window must stay the full frame"
alpha = lambda x, y: img.getpixel(x, y)[3]
for x, y, inside in ((128, 32, True), (113, 17, True), (142, 46, True), (110, 32, False), (146, 32, False),
                     (128, 14, False)):
    assert (alpha(x, y) > 0.99) == inside, f"pixel ({x}, {y}) alpha {alpha(x, y)}, expected {'filled' if inside else 'empty'}"
filled = sum(1 for y in range(0, 48) for x in range(96, 192) if alpha(x, y) > 0.5)
assert abs(filled - 32 * 32) <= 48, f"{filled} filled pixels, expected the 2x2 unit square (1024)"
print("M06_crop_overscan OK")
