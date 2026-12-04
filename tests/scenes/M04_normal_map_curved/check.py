# hython check: a tangent-space bump map (bump.png, asymmetric in u and v) on curved surfaces, lit by a
# distant light. Scene by tools/make_curved_normal_scene.py; 32 px/unit, objects at x = -4, 0, 4.
#  1. Shading normal of the UV sphere (left) against the analytic one. Where the UVs are mirrored (these are:
#     u grows with the azimuth, v upwards, so (dP/du x dP/dv) points inwards) Karma keeps the bitangent along +v
#     and reverses the tangent, so n = -nx T + ny B + nz N; both channels of the map and the surface
#     handedness are exercised. A frame that ignores the mirroring gives a mean cosine of 0.6.
#  2. Colour against Karma at sample points (4x4 block means measured with Karma 21): flipping the red or green
#     channel or the handedness raises the mean error from about 0.007 to 0.02 or more.
import math
import sys
import numpy as np
import OpenImageIO as oiio

path = sys.argv[1]
color = oiio.ImageBuf(path, 0, 0).get_pixels(oiio.FLOAT)
normal = oiio.ImageBuf(path, 1, 0).get_pixels(oiio.FLOAT)[..., :3]
assert color.shape[:2] == (128, 384)

R, K = 1.5, 0.06
def rx(a): c, s = math.cos(a), math.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def ry(a): c, s = math.cos(a), math.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
local_to_world = ry(math.radians(30)) @ rx(math.radians(20))  # rotateXYZ (20, 30, 0)

py, px = np.mgrid[0:128, 0:384]
dx = ((px + 0.5) - 192) / 32 + 4
dy = (64 - (py + 0.5)) / 32
inside = dx ** 2 + dy ** 2 < (0.85 * R) ** 2
world = np.stack([dx, dy, np.sqrt(np.maximum(R * R - dx ** 2 - dy ** 2, 0))], -1)[inside]
x, y, z = (world @ local_to_world).T  # local position
theta, phi = np.arccos(np.clip(y / R, -1, 1)), np.arctan2(z, x) % (2 * math.pi)
u, v = phi / (2 * math.pi), 1 - theta / math.pi
slope_u = 2 * math.pi * 2 * np.cos(2 * math.pi * 2 * u) * K
slope_v = 0.5 * 2 * math.pi * 3 * np.cos(2 * math.pi * 3 * v + 1) * K
tex = np.stack([-slope_u, -slope_v, np.ones_like(u)], -1)
tex /= np.linalg.norm(tex, axis=1, keepdims=True)
T = np.stack([-np.sin(phi), 0 * phi, np.cos(phi)], -1)
B = np.stack([-np.cos(theta) * np.cos(phi), np.sin(theta), -np.cos(theta) * np.sin(phi)], -1)
N = np.stack([np.sin(theta) * np.cos(phi), np.cos(theta), np.sin(theta) * np.sin(phi)], -1)
expected = (-tex[:, :1] * T + tex[:, 1:2] * B + tex[:, 2:] * N) @ local_to_world.T
got = normal[inside]
cosine = (got * expected).sum(1) / np.linalg.norm(got, axis=1)
assert cosine.mean() > 0.99, f"sphere: mean cosine to the expected shading normal {cosine.mean():.3f}"

KARMA = {
    "sphere": [
        (64, 35, 0.0946), (49, 49, 0.0299), (64, 49, 0.0913), (78, 49, 0.0974),
        (35, 64, 0.0000), (49, 64, 0.0142), (64, 64, 0.0401), (78, 64, 0.0500),
        (92, 64, 0.0535), (49, 78, 0.0625), (64, 78, 0.0795), (78, 78, 0.0735),
        (64, 92, 0.0631),
    ],
    "sphere_subd": [
        (192, 35, 0.0957), (177, 49, 0.0319), (192, 49, 0.0909), (206, 49, 0.0972),
        (163, 64, 0.0037), (177, 64, 0.0145), (192, 64, 0.0405), (206, 64, 0.0493),
        (220, 64, 0.0526), (177, 78, 0.0631), (192, 78, 0.0794), (206, 78, 0.0728),
        (192, 92, 0.0631),
    ],
    "cube_subd": [
        (320, 49, 0.0657), (312, 56, 0.0508), (320, 56, 0.0736), (327, 56, 0.0881),
        (305, 64, 0.0164), (312, 64, 0.0094), (320, 64, 0.0829), (327, 64, 0.0908),
        (334, 64, 0.0716), (312, 71, 0.0188), (320, 71, 0.0451), (327, 71, 0.0413),
        (320, 78, 0.0695),
    ],
}
LIMIT = {"sphere": 0.011, "sphere_subd": 0.011, "cube_subd": 0.015}
for name, points in KARMA.items():
    err = np.mean([abs(color[y - 2:y + 2, x - 2:x + 2, 0].mean() - want) for x, y, want in points])
    assert err < LIMIT[name], f"{name}: mean error against Karma {err:.4f} (limit {LIMIT[name]})"
print("M04_normal_map_curved OK")
