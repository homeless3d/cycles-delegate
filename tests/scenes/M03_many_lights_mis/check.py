# hython check: 384 rect lights over a diffuse floor (x < 0) and a mirror (x > 0), seen from above (16 px per unit, x = 0 at
# column 48, y = 0 at row 32). Core patch 0052 finds the lights a ray hits through a hierarchy of their boxes: the render statistics
# in the EXR header give its nodes (absent before the patch, when every ray tested all 384 lights). The image is analytic:
# - the mirror shows each light at its radiance (10; metal F0 1 head on) and black between them, 16 % of the area lit;
# - the diffuse floor is lit by all the lights: 0.5 / pi x their irradiance, integrated here over every light.
import math
import sys
import OpenImageIO as oiio

exr = sys.argv[1]
a = oiio.ImageInput.open(exr).read_image(oiio.FLOAT)
meta = {x.name: x.value for x in oiio.ImageInput.open(exr).spec().extra_attribs}
assert a.shape[:2] == (64, 96), a.shape
nodes = meta.get("cycles:lights:hierarchy_nodes")
assert meta.get("cycles:lights:count") == 384, f"lights in the kernel: {meta.get('cycles:lights:count')}"
assert nodes is not None and nodes >= 2 * 384 // 4 - 1, f"nodes of the light hierarchy: {nodes}"


def lum(r0, r1, c0, c1):
    return float(a[r0:r1, c0:c1, :3].mean())


# Mirror: the light centred at (0.25 + 0.5 i, 0.25 + 0.5 j) covers columns 51 + 8 i, 52 + 8 i and rows 27 - 8 j, 28 - 8 j
for i in range(5):
    for j in (-2, -1, 0, 1):
        c, r = 51 + 8 * i, 27 - 8 * j
        got = lum(r, r + 2, c, c + 2)
        assert abs(got - 10) < 0.3, f"mirror image of the light at column {c}, row {r}: {got:.3f}, want 10"
        gap = lum(r + 4, r + 5, c + 4, c + 5)
        assert gap < 0.05, f"mirror between the lights near column {c + 4}, row {r + 4}: {gap:.3f}, want 0"
mean = lum(0, 64, 48, 96)
assert abs(mean - 1.6) < 0.05, f"mirror mean {mean:.4f}, want 1.6 (16 % of the area at 10)"

# Diffuse floor at x = -1.5 .. -1.25, y = 0 .. 0.25 (columns 24 to 27, rows 28 to 31): irradiance of the 24 x 16 lights
def irradiance(px, py, n=6):
    e = 0.0
    for r in range(16):
        for c in range(24):
            lx, ly = (c - 11.5) * 0.5, (r - 7.5) * 0.5
            for u in range(n):
                for v in range(n):
                    dx = lx - 0.1 + 0.2 * (u + 0.5) / n - px
                    dy = ly - 0.1 + 0.2 * (v + 0.5) / n - py
                    d2 = dx * dx + dy * dy + 1.0
                    e += 10.0 * (0.04 / (n * n)) / (d2 * d2)  # L dA cos cos / d^2, both cosines 1 / d
    return e


want = sum(0.5 / math.pi * irradiance(-1.5 + (k + 0.5) / 16, (m + 0.5) / 16, 3) for k in range(4) for m in range(4)) / 16
got = lum(28, 32, 24, 28)
assert abs(got - want) < 0.04 * want, f"diffuse floor {got:.4f}, want {want:.4f}"
print(f"M03_many_lights_mis OK (nodes {nodes}, mirror {mean:.4f}, diffuse {got:.4f} / {want:.4f})")
