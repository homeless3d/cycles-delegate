# hython check: adaptive subdivision is diced on several threads (core patch 0050) and gives what dicing on one thread gave.
# Cycles 4.4 diced the meshes one after the other, each on one thread. The render statistic cycles:geometry:dicing_threads
# (EXR header) counts the threads that diced in the last scene update; release 1.21.0 has no such statistic and diced on one.
# The image must be the one of the serial code: the same coverage and brightness (values of release 1.21.0, which renders
# this scene identically to the patched one on Houdini 22), and no pinholes along the borders of patches.
import os
import sys
import OpenImageIO as oiio

path = sys.argv[1]
image = oiio.ImageBuf(path)
spec = image.spec()
meta = {a.name: a.value for a in spec.extra_attribs}
w, h = spec.width, spec.height
assert (w, h) == (256, 128)

threads = meta.get("cycles:geometry:dicing_threads")
assert threads is not None, "no cycles:geometry:dicing_threads statistic: dicing is not the parallel one (core patch 0050)"
cpus = os.cpu_count() or 1
print(f"dicing threads {threads:.0f} of {cpus} CPUs")
if cpus >= 4:
    assert threads >= 2, f"diced on {threads:.0f} thread(s) with {cpus} CPUs"

stats = oiio.ImageBufAlgo.computePixelStats(image)
alpha, grey = stats.avg[3], stats.avg[0]
print(f"coverage {alpha:.5f}, mean {grey:.5f}")
# release 1.21.0 (serial dicing), Houdini 22: coverage 0.41436, mean 0.060285
assert abs(alpha - 0.41436) < 0.004, f"coverage {alpha:.5f}, serial dicing gave 0.41436"
assert abs(grey - 0.060285) < 0.002, f"mean {grey:.5f}, serial dicing gave 0.060285"

# a crack between patches shows the black background through the displaced surface: a transparent pixel among opaque ones
pixels = image.get_pixels(oiio.FLOAT)
holes = []
for y in range(1, h - 1):
    for x in range(1, w - 1):
        if pixels[y][x][3] < 0.5 and all(pixels[y + dy][x + dx][3] > 0.99 for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy):
            holes.append((x, y))
assert not holes, f"pinholes at {holes[:10]}"
print("M04_dicing_parallel OK")
