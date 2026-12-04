# hython check: scene fog. A 16-unit cube marked karma:object:volumeuniform with a volume-only material
# (kma_volume absorption 0.1, no surface) in front of an emissive backdrop: rays crossing z 8 to -5
# traverse 13 units, so the transmittance is exp(-1.3) = 0.2725 (analytic; Karma's coarse volume
# sampling gave 0.25). Pixels outside the cube see the backdrop unchanged.
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (32, 32)
px = lambda x, y: img.getpixel(x, y)[0]
bg = px(2, 16)
assert bg > 1.0 and abs(px(29, 16) - bg) < 0.02 * bg, f"backdrop {bg}"
want = math.exp(-1.3)
for x, y in ((16, 16), (12, 12), (19, 20)):
    got = px(x, y) / bg
    assert abs(got - want) < 0.05 * want, f"fog transmittance at ({x}, {y}): {got:.4f}, analytic {want:.4f}"
print("M05_scene_fog OK")
