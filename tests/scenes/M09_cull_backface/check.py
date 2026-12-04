# hython check: Karma's per-object Backface Culling (scene.usda), core patch 0030. Karma 22 (22.0.466) culls by the direction of
# every ray, shadow rays included (they go from the backdrop towards the light): a quad facing the camera and the light, with back
# faces culled, is seen but casts no shadow (its shadow rays meet its back); facing away, it is not seen and casts its shadow. Front
# face culling the other way round. Region means, Karma 22 / Cycles: quad 0.444 / 0.445, lit backdrop 0.277 / 0.279, shadow 0 / 0.01,
# a culled quad's place (the backdrop, partly in its own shadow) 0.18 / 0.21 (the penumbra of the two suns differs).
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 128)


def mean(x0, x1, y0, y1):
    return sum(img.getpixel(x, y)[0] for x in range(x0, x1) for y in range(y0, y1)) / ((x1 - x0) * (y1 - y0))


KINDS = {"quad": lambda v: abs(v - 0.444) <= 0.05, "lit": lambda v: abs(v - 0.277) <= 0.03, "shadow": lambda v: v <= 0.05,
         "culled": lambda v: 0.1 <= v <= 0.25}
# (name, body region, shadow region, what the body shows, what the shadow region shows); rows 24..40 is y = 2, 88..104 y = -2
CASES = [("back culled, facing the camera", (40, 56, 24, 40), (18, 30, 24, 40), "quad", "lit"),
         ("back culled, facing away", (136, 152, 24, 40), (112, 126, 24, 40), "culled", "shadow"),
         ("front culled, facing the camera", (40, 56, 88, 104), (18, 30, 88, 104), "culled", "shadow"),
         ("front culled, facing away", (136, 152, 88, 104), (112, 126, 88, 104), "quad", "lit"),
         # a transform that mirrors keeps the side the quad was wound to face, in Karma as in Cycles' shading
         ("back culled, mirrored, facing the camera", (88, 104, 24, 40), (70, 78, 24, 40), "quad", "lit"),
         ("back culled, mirrored, facing away", (88, 104, 88, 104), (70, 78, 88, 104), "culled", "shadow")]
for name, body, shadow, want_body, want_shadow in CASES:
    b, s = mean(*body), mean(*shadow)
    assert KINDS[want_body](b), f"{name}: body {b:.3f}, expected {want_body}"
    assert KINDS[want_shadow](s), f"{name}: shadow region {s:.3f}, expected {want_shadow}"
    print(f"{name}: body {b:.3f} ({want_body}), shadow region {s:.3f} ({want_shadow})")
assert KINDS["lit"](mean(110, 130, 56, 72)), "the backdrop between the quads must be lit"
print("M09_cull_backface OK")
