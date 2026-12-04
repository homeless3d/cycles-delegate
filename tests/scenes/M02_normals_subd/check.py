# hython check: authored normals on a subdivided mesh. Karma 21 ignores them (vertex or faceVarying) and
# shades the limit surface, so the three cubes must look identical and match Karma's mean colour (0.065).
import sys
import numpy as np
import OpenImageIO as oiio

path = sys.argv[1]
color = oiio.ImageBuf(path, 0, 0).get_pixels(oiio.FLOAT)
normal = oiio.ImageBuf(path, 1, 0).get_pixels(oiio.FLOAT)[..., :3]
assert color.shape[:2] == (64, 192)

means = []
for i, name in enumerate(("plain", "vertex normals", "faceVarying normals")):
    cols = slice(i * 64, (i + 1) * 64)
    mask = color[:, cols, 3] > 0.99
    for _ in range(3):
        mask = mask & np.roll(mask, 1, 0) & np.roll(mask, -1, 0) & np.roll(mask, 1, 1) & np.roll(mask, -1, 1)
    assert 250 < mask.sum() < 450, f"{name}: {mask.sum()} px (the cube should round off into a sphere)"
    means.append(color[:, cols, 0][mask].mean())
    centre = normal[32, i * 64 + 32]
    assert centre[2] > 0.98, f"{name}: centre normal {centre}"
    assert abs(means[-1] - 0.065) < 0.004, f"{name}: mean {means[-1]:.4f}, Karma 0.065"
assert max(means) - min(means) < 0.002, f"authored normals changed the subdivided shading: {means}"
print("M02_normals_subd OK")
