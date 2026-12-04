# hython check: a distant light that turns over the shutter (see scene.usda): the sphere's shading and its shadow on the floor
# smear. The image, in 16 pixel blocks, against Karma 22's.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import OpenImageIO as oiio
import karmaref

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (400, 200)
ref = karmaref.Reference(HERE, block=16, mean=0.012, largest=0.06)
ref.check("image", img.get_pixels(oiio.FLOAT)[:, :, :3])
ref.finish()
print("M06_motionblur_light_distant OK")
