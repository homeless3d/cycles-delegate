# hython check: same animated scene as M06_motionblur_xform with the disableMotionBlur render
# setting (husk forwards it): the slider and the spinner stay sharp at their frame-2 position.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
alpha = lambda x, y: img.getpixel(x, y)[3]
# slider: x in [-0.5, 0.5] at y = 2.5 -> px 88..104, row 8
assert alpha(96, 8) == 1.0 and alpha(90, 8) == 1.0 and alpha(70, 8) == 0.0 and alpha(122, 8) == 0.0, "slider is blurred"
# spinner: horizontal bar, 6 x 0.5 centred on (0, -1) -> px 48..144, rows 60..68
assert alpha(130, 64) == 1.0 and alpha(60, 64) == 1.0 and alpha(130, 52) == 0.0 and alpha(130, 76) == 0.0, "spinner is blurred"
print("M06_motionblur_disabled OK")
