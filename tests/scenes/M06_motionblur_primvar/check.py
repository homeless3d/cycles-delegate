# hython check: a colour (displayColor) that changes over the shutter on prims that stand still (see scene.usda): red, green, red
# over frames 1 to 3, so over the shutter of one frame centred on frame 2 every colour is mixed (a quarter red, three quarters green
# for the constant one). Cycles has no attribute that changes in time; the delegate gives the primvar its mean over the shutter.
# The image, in 8 pixel blocks, against Karma 22's (the middle of each quad within 0.035); the red of the constant prim is not zero
# (its frame colour is pure green).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import karmaref

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
pixels = img.get_pixels(oiio.FLOAT)
ref = karmaref.Reference(HERE, block=8, mean=0.01, largest=0.1)  # the edges of the quads: Karma's pixel filter is wider
ref.check("image", pixels[:, :, :3])
ref.finish()
if not ref.recording:
    blocks = ref.blocks(pixels[:, :, :3])
    karma = __import__("numpy").array(ref.values["image"])
    for row in (7, 10, 14):  # the middle of the constant, vertex and per face quads
        worst = float(abs(blocks[row, 22:28] - karma[row, 22:28]).max())  # the blocks wholly inside x -3 .. 3
        print(f"block row {row}: largest difference {worst:.3f} inside the quad")
        assert worst < 0.035, (row, worst)  # Karma's own noise across one quad of one colour reaches 0.03
    constant = pixels[int(100 - 10 * 4) - 6:int(100 - 10 * 4) + 6, 180:220, :3].mean(axis=(0, 1))
    print("constant row mean colour", constant)
    assert constant[0] > 0.05 and constant[1] > constant[0], constant
print("M06_motionblur_primvar OK")
