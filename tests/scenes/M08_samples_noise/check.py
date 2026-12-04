# hython check: sampling settings. scene.usda uses the Karma names (varianceaa_maxsamples 256,
# varianceaa_minsamples 8, varianceaa_thresh 0.05, randomseed 1); the variants below override them
# with the `cycles:` names. Expectations are analytic/relative, not Karma-measured: Karma's image
# noise cannot be compared sample for sample.
#  - totalSamples / numCompletedSamples in the EXR come from the delegate's GetRenderStats
#  - a noise threshold stops adaptive sampling before the maximum, a stricter one renders more
#  - few samples are noisier than many (second difference of the smooth shading)
#  - the time limit ends a render with an unreachable sample count after about that many seconds
#  - the same seed gives the same image, another seed a different one
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import OpenImageIO as oiio
import variant

here = os.path.dirname(os.path.abspath(__file__))


def noise(img):
    v = [[img.getpixel(x, y)[0] for x in range(32)] for y in range(32)]
    total = mean = n = 0
    for y in range(4, 28):
        for x in range(4, 27):
            total += abs(v[y][x - 1] - 2 * v[y][x] + v[y][x + 1])
            mean += v[y][x]
            n += 1
    return total / n / (mean / n)


def pixels(img):
    return [img.getpixel(x, y)[0] for y in range(32) for x in range(32)]


img = oiio.ImageBuf(sys.argv[1])
spec = oiio.ImageInput.open(sys.argv[1]).spec()
meta = {a.name: a.value for a in spec.extra_attribs}
assert meta["totalSamples"] == 256, meta.get("totalSamples")
assert 8 <= meta["numCompletedSamples"] < 256, f"adaptive sampling should stop early: {meta['numCompletedSamples']}"
# the keys Houdini's own statistics (the viewport overlay, the Render Stats panel) read, next to the delegate's: a finished render
assert abs(meta["fractionDone"] - 1.0) < 1e-6 and meta["percentDone"] == 100.0, (meta.get("fractionDone"), meta.get("percentDone"))
assert meta["rendererStage"] == "Done" and meta["totalClockTime"] > 0, (meta.get("rendererStage"), meta.get("totalClockTime"))
assert meta["renderProgressAnnotation"] == f"Sample {meta['numCompletedSamples']} of 256", meta.get("renderProgressAnnotation")
assert meta["totalMemory"] > 0 and meta["peakMemory"] >= meta["totalMemory"] and meta["renderStatsAnnotation"], meta.get("totalMemory")

_, strict, _ = variant.render(here, "float cycles:noise_threshold = 0.001", "strict")
assert strict["numCompletedSamples"] >= 4 * meta["numCompletedSamples"], (strict["numCompletedSamples"], meta["numCompletedSamples"])

few, fmeta, _ = variant.render(here, "int cycles:samples = 4\nbool cycles:adaptive_sampling = 0", "few")
many, mmeta, _ = variant.render(here, "int cycles:samples = 256\nbool cycles:adaptive_sampling = 0", "many")
assert fmeta["numCompletedSamples"] == 4 and mmeta["numCompletedSamples"] == 256, (fmeta, mmeta)
assert noise(few) > 2 * noise(many), (noise(few), noise(many))

_, tmeta, _ = variant.render(here, "int cycles:samples = 1000000\nbool cycles:adaptive_sampling = 0\nfloat cycles:time_limit = 1", "limit")
assert 0.9 <= tmeta["totalTime"] <= 5.0, tmeta["totalTime"]
assert 0 < tmeta["numCompletedSamples"] < 1000000, tmeta["numCompletedSamples"]

fast = "int cycles:samples = 4\nbool cycles:adaptive_sampling = 0\n"
a = pixels(variant.render(here, fast + "int cycles:seed = 7", "seed7a")[0])
b = pixels(variant.render(here, fast + "int cycles:seed = 7", "seed7b")[0])
c = pixels(variant.render(here, fast + "int cycles:seed = 8", "seed8")[0])
if os.environ.get("CYCLES_DEVICE", "cpu") == "cpu":
    assert a == b, "same seed must give the same image"
else:  # a GPU adds a pixel's samples in the order its paths finish: the same up to the last bits of a float
    assert max(abs(x - y) for x, y in zip(a, b)) < 1e-4, "same seed must give the same image"
assert max(abs(x - y) for x, y in zip(a, c)) > 1e-4, "another seed must change the noise"
print("M08_samples_noise OK")
