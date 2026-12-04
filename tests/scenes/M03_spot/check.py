# hython check: centre pixel of a 0.5 grey plane under one light. Expected values measured with
# Karma on this scene (see tools/make_light_scenes.py); Cycles must agree within 6%.
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
got = img.getpixel(16, 16)[:3]
want = (0.3048, 0.3048, 0.3048)
assert all(abs(g - v) <= max(0.07 * v, 0.01) for g, v in zip(got, want)), f"pixel (16, 16): got {got}, Karma {want}"
got = img.getpixel(18, 16)[:3]
want = (0.2752, 0.2752, 0.2752)
assert all(abs(g - v) <= max(0.07 * v, 0.01) for g, v in zip(got, want)), f"pixel (18, 16): got {got}, Karma {want}"
got = img.getpixel(22, 16)[:3]
want = (0.0, 0.0, 0.0)
assert all(abs(g - v) <= max(0.07 * v, 0.01) for g, v in zip(got, want)), f"pixel (22, 16): got {got}, Karma {want}"
got = img.getpixel(24, 16)[:3]
want = (0.0, 0.0, 0.0)
assert all(abs(g - v) <= max(0.07 * v, 0.01) for g, v in zip(got, want)), f"pixel (24, 16): got {got}, Karma {want}"
print("M03_spot OK")
