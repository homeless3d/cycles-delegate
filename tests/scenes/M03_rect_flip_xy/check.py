# hython check: the rect light texture quads.exr (8 x 8 pixels: red top left, green top right, blue bottom left, yellow
# bottom right; written with OIIO) on a 6 x 6 rect light 4 units above the plane, Karma's "Flip Rectangle Light Texture" =
# Flip XY. The plane is lit by the whole light, so each quadrant of the image is a mix of all four colours; the quadrant where
# red dominates (R / (G + B) highest), the one for green and the one for blue tell the orientation. Karma 22 gives
# red in BR, green in BL and blue in TR (its texture is filtered more than Cycles', so its colours are less
# saturated: the ranking is compared, not the values).
# Karma 21 vs 22: Karma 21 has no Flip Rectangle Light Texture property: it always mirrors in X (all four flip scenes look like Flip X there). Cycles reads the
# property on both versions; the expectation is Karma 22's.
import sys
import OpenImageIO as oiio

img = oiio.ImageInput.open(sys.argv[1]).read_image(oiio.FLOAT)
assert img.shape[:2] == (32, 32), img.shape
AT = {"TL": (4, 4), "TR": (4, 20), "BL": (20, 4), "BR": (20, 20)}
mean = {k: img[r:r + 8, c:c + 8, :3].reshape(-1, 3).mean(axis=0) for k, (r, c) in AT.items()}
best = lambda f: max(mean, key=lambda k: f(mean[k]))
assert best(lambda v: v[0] / (v[1] + v[2])) == "BR", "red quadrant"
assert best(lambda v: v[1] / (v[0] + v[2])) == "BL", "green quadrant"
assert best(lambda v: v[2] / (v[0] + v[1])) == "TR", "blue quadrant"
print("M03_rect_flip_xy OK")
