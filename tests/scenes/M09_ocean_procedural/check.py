# hython check: a real Houdini Procedural: Ocean (scene.usda; tools/make_m9_procedural_scenes.py). husk runs it before the render for any
# delegate, so the delegate gets the displaced ocean mesh. The grid lies in the XZ plane and the orthographic camera sees it edge on: the
# silhouette (the topmost row with alpha > 0.5) of every 8th column follows the highest wave crest behind it. Karma 22 (this scene, 16 spp)
# below; the flat grid would sit at row 64. Cycles is within a pixel or two (it is one pixel lower at most columns: the pixel filters).
import sys
import OpenImageIO as oiio

KARMA = [35, 39, 45, 51, 51, 47, 46, 38, 34, 41, 44, 44, 40, 37, 47, 57, 58, 54, 56, 55, 56, 48, 46, 38]
img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def top(x):
    return next((y for y in range(128) if img.getpixel(x, y)[3] > 0.5), None)


rows = [top(x) for x in range(0, 192, 8)]
print("silhouette rows:", rows)
worst = max(abs(r - k) for r, k in zip(rows, KARMA))
assert worst <= 2, f"silhouette differs from Karma's by {worst} px: {rows} against {KARMA}"
print(f"M09_ocean_procedural OK (worst {worst} px from Karma 22)")
