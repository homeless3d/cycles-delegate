# hython check: denoising with OpenImageDenoise. scene.usda is a smooth shaded plane rendered with 2 samples (noisy,
# no denoising); the variants add the settings. Expectations are relative: noise (the mean second difference between
# neighbouring pixels over the mean, as in M08_samples_noise, where the shading itself contributes about 1%)
# must drop by a large factor, the mean of the image must not move (the denoised mean equals the noisy mean),
# and the guiding passes (albedo, normal) must not change. Names: `cycles:denoise`, `cycles:denoise_start_sample`,
# `cycles:denoise_use_albedo`, `cycles:denoise_use_normals`; Karma's `karma:global:imagefilter` (the "denoise" filter,
# OIDN) is an alias. husk does not run Karma's image filters itself, so the delegate denoising does not double up.
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "..", "lib"))
import numpy as np
import variant
from exrlayers import read_layers

def stats(path):
    layers, _ = read_layers(path)
    c = layers["C"][4:28, 4:27, 0]
    noise = np.abs(c[:, :-2] - 2 * c[:, 1:-1] + c[:, 2:]).mean() / c.mean()
    return noise, c.mean(), layers

def render(lines, tag):
    exr_buf, meta, log = variant.render(here, lines, tag)
    path = os.path.join(os.path.dirname(os.path.dirname(here)), "out", os.path.basename(here), "variants", tag + ".exr")
    return stats(path) + (log,)

noisy, noisy_mean, noisy_layers = stats(sys.argv[1])
assert noisy > 0.07, f"the 2 sample image should be noisy: {noisy}"

OIDN = '''string karma:global:imagefilter = "[\\"denoise\\",{\\"engine\\":\\"oidn\\",\\"use_n_input\\":true,\\"use_albedo_input\\":true}]"'''
for lines, tag in [("bool cycles:denoise = 1", "denoise"),
                   ("bool cycles:denoise = 1\nbool cycles:denoise_use_albedo = 0\nbool cycles:denoise_use_normals = 0", "noguide"),
                   (OIDN, "karma_filter")]:
    noise, mean, layers, log = render(lines, tag)
    assert noise < noisy / 2, f"{tag}: noise {noise:.3f} vs noisy {noisy:.3f}"
    assert abs(mean - noisy_mean) < 0.03 * noisy_mean, f"{tag}: mean {mean:.4f} vs noisy {noisy_mean:.4f}"
    # the guiding data are not written into the other AOVs
    assert np.allclose(layers["albedo"][8:24, 8:24], 0.5, atol=0.01) and np.allclose(layers["N"][8:24, 8:24], (0, 0, 1), atol=0.01), tag
    print(f"{tag}: noise {noisy:.3f} -> {noise:.3f}, mean {noisy_mean:.4f} -> {mean:.4f}")

# OIDN quality (`cycles:denoise_quality`): every level denoises (M07_denoise_aov: a render var can opt out)
for quality in ("balanced", "fast"):
    noise, _, _, _ = render(f"bool cycles:denoise = 1\ntoken cycles:denoise_quality = \"{quality}\"", "quality_" + quality)
    assert noise < noisy / 2, f"quality {quality}: {noise:.3f} vs {noisy:.3f}"

# the start sample only delays denoising of the progressive (viewport) image: the final image is always denoised
noise, _, _, _ = render("bool cycles:denoise = 1\nint cycles:denoise_start_sample = 100", "late")
assert noise < noisy / 2, f"late start: {noise:.3f} vs {noisy:.3f}"
# an unknown filter only warns
noise, _, _, log = render('string karma:global:imagefilter = "[\\"uv_enlarger\\",{\\"scheme\\":\\"avgfill\\"}]"', "otherfilter")
assert noise > noisy * 0.7 and "no Cycles equivalent" in log, log
print("M07_denoise OK")
