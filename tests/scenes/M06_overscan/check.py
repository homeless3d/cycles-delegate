# hython check: overscan. dataWindowNDC = (-0.25, -0.25, 1.25, 1.25) on a 192x96 frame renders 288x144
# pixels, 48 beyond the frame on the left and right and 24 above and below (Karma H21 writes the
# same data window, (-48, -24) 288x144 inside the 192x96 display window). Ortho camera, 16 px per
# unit, x = 0 at px 96, y = 0 at row 48 (display window coordinates).
#  - square x 1..3, y 0..2: px 112..144, rows 16..48
#  - square x -5..-4, y -3..-2: px 16..32, rows 80..96
#  - square x -7.5..-6.5, y -1..1: px -24..-8, rows 32..64, only visible thanks to the overscan
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
spec = img.spec()
assert (spec.x, spec.y, spec.width, spec.height) == (-48, -24, 288, 144), (spec.x, spec.y, spec.width, spec.height)
assert (spec.full_width, spec.full_height) == (192, 96), "the display window must stay the frame"
alpha = lambda x, y: img.getpixel(x, y)[3]
for x, y, inside in ((128, 32, True), (24, 88, True), (-16, 48, True), (-30, 48, False), (-4, 48, False),
                     (-16, 20, False), (-16, 70, False), (60, 60, False)):
    assert (alpha(x, y) > 0.99) == inside, f"pixel ({x}, {y}) alpha {alpha(x, y)}, expected {'filled' if inside else 'empty'}"
filled = sum(1 for y in range(-24, 120) for x in range(-48, 240) if alpha(x, y) > 0.5)
assert abs(filled - (32 * 32 + 16 * 16 + 16 * 32)) <= 80, f"{filled} filled pixels, expected 1792"
print("M06_overscan OK")
