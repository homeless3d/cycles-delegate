# hython check: face-varying (and left handed) normals keep the Cycles mesh welded. Cycles has vertex normals only; the
# delegate used to give every triangle corner a vertex of its own as soon as a mesh had face-varying normals, a left handed
# orientation or one normal limited by Karma's 45 degree rule: three vertices a triangle instead of about half a vertex, on most
# production meshes (Houdini writes N as face-varying). A point now gets one vertex per distinct normal of its corners.
# The render statistics cycles:geometry:* (EXR header) count what the scene holds; the three patches must still look alike.
import sys
import OpenImageIO as oiio

path = sys.argv[1]
spec = oiio.ImageInput.open(path).spec()
meta = {a.name: a.value for a in spec.extra_attribs}
image = oiio.ImageBuf(path)

# 3 patches of 8 x 8 quads (81 points, 128 triangles) and a cube with a normal per face (8 points with 3 normals each, 12 triangles)
assert meta.get("cycles:geometry:triangles") == 3 * 128 + 12, meta.get("cycles:geometry:triangles")
vertices = meta.get("cycles:geometry:vertices")
assert vertices == 3 * 81 + 24, f"{vertices} vertices, {3 * 81 + 24} expected (welded); {3 * 3 * 128 + 36} is one per triangle corner"


def block(cx, cy, r=3):
    """Mean colour of a (2r+1)^2 block at pixel (cx, cy)."""
    s = [0.0, 0.0, 0.0, 0.0]
    for y in range(cy - r, cy + r + 1):
        for x in range(cx - r, cx + r + 1):
            p = image.getpixel(x, y)
            for c in range(4):
                s[c] += p[c]
    return [v / (2 * r + 1) ** 2 for v in s]


# 12.8 px a unit, the patches at x = -7.5, -2.5 and 2.5, the cube at 7.5
def px(x, y):
    return int(128 + x * 12.8), int(32 - y * 12.8)


for dx, dy in ((0, 0), (-0.6, 0.6), (0.6, -0.6), (0.6, 0.6), (-0.6, -0.6)):
    ref = block(*px(-7.5 + dx, dy))
    assert ref[3] > 0.99, f"vertex patch missing at {dx, dy}"
    for name, x in (("face-varying", -2.5), ("left handed", 2.5)):
        got = block(*px(x + dx, dy))
        assert abs(got[0] - ref[0]) < max(0.05 * ref[0], 0.004), f"{name} patch at {dx, dy}: {got[0]:.4f}, vertex normals {ref[0]:.4f}"
# shading changes across the patch (smooth normals): its left and right edges differ
left, right = block(*px(-7.5 - 0.7, 0))[0], block(*px(-7.5 + 0.7, 0))[0]
assert abs(left - right) > 0.2 * max(left, right), f"the patch looks flat: {left:.4f} {right:.4f}"
# the cube keeps its hard edges: three faces of clearly different brightness
faces = sorted(block(*px(7.5 + dx, dy), 2)[0] for dx, dy in ((-0.5, -0.2), (0.5, -0.2), (0, 0.6)))
assert faces[2] - faces[0] > 0.3 * faces[2], f"cube faces {faces}"
print("M02_normals_weld OK")
