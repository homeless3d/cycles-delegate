# hython check: the UV tangents of a mesh (20 bytes a triangle corner, and a mikktspace pass) are computed only when one of
# its shaders reads them (a tangent-space normal map, a UV tangent), and a primvar is copied into Cycles only when a shader
# reads it. Both used to be made for every uv map and primvar of every mesh: on a production set (NVIDIA's Attic has four
# float2 primvars on every mesh, the ALab a `pref` on every subdivision surface) hundreds of MB, and the largest single cost of
# building a big mesh.
# The attribute memory of the scene is a render statistic (cycles:geometry:attribute_bytes, EXR header). Binding the plain
# material everywhere must save exactly the tangents of the two mapped quads (a triangulated quad has 6 corners, a
# Catmull-Clark quad 4 before dicing); the normal map must still tilt the shading (Karma: M04_normal_map).
import os
import sys
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import variant

path = sys.argv[1]
meta = {a.name: a.value for a in oiio.ImageInput.open(path).spec().extra_attribs}
image = oiio.ImageBuf(path)
scene_dir = os.path.dirname(os.path.abspath(__file__))
_, plain_meta, _ = variant.render(scene_dir, tag="all_plain", prims='''
over "World"
{
    over "mapped"
    {
        rel material:binding = </World/Materials/plain>
    }
    over "mapped_subd"
    {
        rel material:binding = </World/Materials/plain>
    }
}
''')
mapped, plain = meta.get("cycles:geometry:attribute_bytes"), plain_meta.get("cycles:geometry:attribute_bytes")
assert mapped is not None and plain is not None, "no cycles:geometry:attribute_bytes statistic"
assert mapped - plain == (6 + 4) * (16 + 4), f"normal maps cost {mapped - plain} bytes of attributes, the tangents of 10 corners are 200"
# `pref` (a vertex primvar no shader reads) costs nothing: it was 16 bytes a triangle corner
_, nopref_meta, _ = variant.render(scene_dir, tag="no_pref", prims='''
over "World"
{
    over "plain"
    {
        point3f[] primvars:pref = None
    }
}
''')
nopref = nopref_meta.get("cycles:geometry:attribute_bytes")
assert nopref == mapped, f"an unread primvar costs {mapped - nopref} bytes of attributes"


def mean(cx, cy, r=4):
    return sum(image.getpixel(x, y)[0] for x in range(cx - r, cx + r + 1) for y in range(cy - r, cy + r + 1)) / (2 * r + 1) ** 2


# 16 px a unit: the quads at x = -4, 0 and 4
plain_px, mapped_px, subd_px = mean(32, 32), mean(96, 32), mean(160, 32)
assert mapped_px > 1.15 * plain_px, f"the normal map does not turn the quad to the light: {mapped_px:.4f} vs plain {plain_px:.4f}"
assert subd_px > 1.15 * plain_px, f"the normal map does not turn the subdivided quad to the light: {subd_px:.4f} vs plain {plain_px:.4f}"
print("M04_normal_map_tangents OK", mapped, plain)
