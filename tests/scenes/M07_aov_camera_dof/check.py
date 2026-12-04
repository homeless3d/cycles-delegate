# hython check: the camera-derived AOVs with depth of field (f/8 focused on z = 0). The values are what Karma 21 wrote on this scene at
# three pixels inside surfaces: Karma averages what each lens sample saw, so its ray origin wanders around the eye by about 0.05 (lens
# samples) and its hit position and distance follow the surface; Cycles' derived values use the pinhole ray through the pixel and agree
# within the same noise. At pixels where the blur of a near surface mixes with another one (the edge of `near`) both renderers
# average and they differ; that is not checked.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
assert list(layers) == ["C", "P", "P_camera", "hitdist", "rayorigin", "raydirection"], list(layers)
EYE = np.array([0.0, 0.0, 12.0])
# pixel (x, y), Karma's P, hitdist, ray direction
karma = [((40, 32), (1.591, -0.1, 0.0), 12.108, (0.132, -0.007, -0.991)),      # on the focused quad
         ((14, 32), (-1.615, -0.044, 6.0), 6.224, (-0.265, -0.01, -0.964)),     # on the near quad, out of focus
         ((32, 10), (0.14, 6.057, -6.0), 19.003, (0.007, 0.32, -0.947))]        # on the wall behind, out of focus
for (x, y), p, dist, direction in karma:
    hit = layers["P"][y, x]
    assert np.allclose(hit, p, atol=0.15), (x, y, hit, p)
    assert abs(layers["hitdist"][y, x, 0] - dist) < 0.1, (x, y, layers["hitdist"][y, x], dist)
    assert np.allclose(layers["raydirection"][y, x], direction, atol=0.02), (x, y, layers["raydirection"][y, x], direction)
    assert np.allclose(layers["rayorigin"][y, x], EYE, atol=0.1), (x, y, layers["rayorigin"][y, x])
    assert np.allclose(layers["P_camera"][y, x], hit - EYE, atol=1e-3), (x, y, layers["P_camera"][y, x])
print("M07_aov_camera_dof OK")
