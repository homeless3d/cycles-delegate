# SPDX-License-Identifier: Apache-2.0
# hython check: the stitching maps of diced meshes are kept only where displacement reads them (core patch 0051). Dicing gave
# every vertex on the border of a cage face an entry in two hash maps of the mesh (a heap node each), kept as long as the mesh;
# only true displacement reads them. The render statistic cycles:geometry:stitching_map_entries (EXR header) counts the entries
# the meshes keep after the scene update: none here (the prism has no displacement, the torus is displaced and its maps freed).
# Release 1.22.0 has no such statistic (it kept the maps of both meshes). The torus must still be stitched (no pinholes along
# the patch borders), with the coverage and brightness of the first render of this scene on Houdini 22 (the production scenes
# measured with the maps kept and without rendered identical images, the internal QA notes finding 9).
import sys
import OpenImageIO as oiio

path = sys.argv[1]
image = oiio.ImageBuf(path)
spec = image.spec()
meta = {a.name: a.value for a in spec.extra_attribs}
w, h = spec.width, spec.height
assert (w, h) == (256, 128)

entries = meta.get("cycles:geometry:stitching_map_entries")
assert entries is not None, "no cycles:geometry:stitching_map_entries statistic: the stitching maps are kept (core patch 0051)"
print(f"stitching map entries kept {entries:.0f}")
assert entries == 0, f"{entries:.0f} stitching map entries kept after the scene update"

stats = oiio.ImageBufAlgo.computePixelStats(image)
alpha, grey = stats.avg[3], stats.avg[0]
print(f"coverage {alpha:.5f}, mean {grey:.5f}")
# Houdini 22: coverage 0.41325, mean 0.06012
assert abs(alpha - 0.41325) < 0.004, f"coverage {alpha:.5f}, expected 0.41325"
assert abs(grey - 0.06012) < 0.002, f"mean {grey:.5f}, expected 0.06012"

# a crack between patches shows the black background through the displaced surface: a transparent pixel among opaque ones
pixels = image.get_pixels(oiio.FLOAT)
holes = []
for y in range(1, h - 1):
    for x in range(1, w - 1):
        if pixels[y][x][3] < 0.5 and all(pixels[y + dy][x + dx][3] > 0.99 for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy):
            holes.append((x, y))
assert not holes, f"pinholes at {holes[:10]}"
print("M04_dicing_stitching_maps OK")
