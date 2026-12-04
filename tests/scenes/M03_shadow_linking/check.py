# hython check: the shadow of the right blocker is dark; the left blocker, excluded from the sun's
# shadow link, casts none. Expected values measured with Karma on this scene.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 64)

lit = img.getpixel(26, 32)[0]    # x = -4.4, where the left blocker would cast its shadow
shadow = img.getpixel(122, 32)[0]  # x = 1.6, shadow of the right blocker
assert abs(lit - 0.0817) <= 0.08 * 0.0817, f"unshadowed plane: got {lit}, Karma 0.0817"
assert shadow < 0.01, f"shadow of the right blocker should be dark, got {shadow}"
print("M03_shadow_linking OK")
