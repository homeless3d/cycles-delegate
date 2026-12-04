# hython check: shading normals and colours of three cubes lit by a distant light (grey 0.5 material).
# Flat (no normals) shows three face normals; smooth (vertex normals) blends between them; hard (faceVarying normals,
# all +Z in object space) is shaded with Karma's rule: a shading normal may lean at most 45 degrees away from the face
# normal and one that points into the surface (90 degrees or more) is replaced by the face normal. The faces of the
# hard cube are therefore not all alike (see docs/lessons.md, "Karma limits the shading normal").
import sys
import OpenImageIO as oiio

path = sys.argv[1]
color = oiio.ImageBuf(path, 0, 0)
normal = oiio.ImageBuf(path, 1, 0)
assert (color.spec().width, color.spec().height) == (192, 64)

def clusters(cx_units):
    """Returns (cluster sizes, covered pixels); clusters group normals within ~11 degrees."""
    cx = int(96 + cx_units * 16)
    found, total = [], 0
    for y in range(8, 56):
        for x in range(cx - 22, cx + 23):
            if color.getpixel(x, y)[3] != 1.0:
                continue
            n = normal.getpixel(x, y)[:3]
            total += 1
            for f in found:
                if sum(a * b for a, b in zip(n, f[0])) > 0.98:
                    f[1] += 1
                    break
            else:
                found.append([n, 1])
    return sorted((f[1] for f in found), reverse=True), total

for name, cx, flat in (("flat", -4, True), ("smooth", 0, False), ("hard", 4, False)):
    sizes, total = clusters(cx)
    assert total > 300, f"{name}: cube missing ({total} px)"
    top3 = sum(sizes[:3]) / total  # anti-aliased edges are the only pixels outside the 3 faces
    if name == "hard":
        assert len(sizes) >= 2 and sizes[0] / total < 0.8, f"{name}: one normal over the whole cube, the 45 degree limit is missing"
    elif flat:
        assert top3 > 0.9, f"{name}: {top3:.2f} of pixels on the three face normals, expected > 0.9"
    else:
        assert top3 < 0.6, f"{name}: {top3:.2f} of pixels on three normals, shading is not smooth"

# Face colours against Karma 22 (2x2 block means at the left front, right front and top face of each cube; Karma 21 is
# the same within 3 %). The hard cube's normal (0, 0, 1) is exactly perpendicular to the left and top faces: there Karma
# picks a side by rounding noise (left black, top 0.0693) and Cycles cannot follow it (it uses the face normal), so those two
# are only bounded. The right front face has the cube's own normal and matches.
def block(x, y):
    return sum(color.getpixel(x + i, y + j)[0] for i in (0, 1) for j in (0, 1)) / 4

FACES = (("left", -10, 8), ("right", 10, 8), ("top", 0, -17))
KARMA = {"flat": (0.0239, 0.0424, 0.0953), "smooth": (0.0149, 0.0422, 0.0832), "hard": (None, 0.0422, None)}
for name, cx in (("flat", 32), ("smooth", 96), ("hard", 160)):
    for (face, dx, dy), want in zip(FACES, KARMA[name]):
        got = block(cx + dx, 32 + dy)
        if want is not None:
            assert abs(got - want) < max(0.08 * want, 0.003), f"{name} {face}: {got:.4f}, Karma {want}"
hard_left, hard_top = block(160 - 10, 40), block(160, 15)
assert hard_left < 0.03, f"hard left face: {hard_left:.4f} (Karma 0)"
assert 0.05 < hard_top < 0.11, f"hard top face: {hard_top:.4f} (Karma 0.0693)"
print("M02_normals OK")
