# hython check: `driver:parameters:aov:cycles:denoise` on a render var. The scene is M07_denoise (a plane at 2 samples, noisy) with
# denoising on: the beauty `C` is denoised, the render var `diffuse` (C<RD>.*L, the same light) has the attribute set to 0 and stays
# noisy. Noise is the mean second difference between neighbouring pixels over the mean, as in M07_denoise.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, _ = read_layers(sys.argv[1])

def noise(name):
    c = layers[name][4:28, 4:27, 0]
    return np.abs(c[:, :-2] - 2 * c[:, 1:-1] + c[:, 2:]).mean() / c.mean(), c.mean()

beauty, beauty_mean = noise("C")
diffuse, diffuse_mean = noise("diffuse")
assert beauty < 0.05, f"the beauty must be denoised: {beauty:.3f}"
assert diffuse > 0.07 and diffuse > 2.5 * beauty, f"the diffuse AOV must stay noisy: {diffuse:.3f} against {beauty:.3f}"
assert abs(diffuse_mean - beauty_mean) < 0.05 * beauty_mean, (diffuse_mean, beauty_mean)  # same light
print(f"M07_denoise_aov OK: noise C {beauty:.3f}, diffuse {diffuse:.3f}")
