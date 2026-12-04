# hython check: the camera-derived AOVs through a fisheye lens (Karma's polar_equidistant lens shader) on a camera that is moved and turned
# 20 degrees about Y. A panoramic camera has its own axes in Cycles, and P_camera, N_camera and the ray data have to come out in the
# camera space of USD (x right, y up, z behind) as Karma writes them. Each pixel is the centre of one of the small spheres; the Karma 21
# values (P_camera, hit distance, direction, origin) were measured on this scene, the sphere hits differ by up to 0.05 (tessellation).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
assert list(layers) == ["C", "P", "P_camera", "hitdist", "rayorigin", "raydirection"], list(layers)
EYE = np.array([0.5, 0.0, 0.0])
c, s = np.cos(np.radians(-20)), np.sin(np.radians(-20))
TO_CAMERA = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])  # the inverse of the camera's turn (the rotation about Y by 20 degrees)
# (x, y) pixel, Karma's P_camera, hitdist and ray direction
karma = [((145, 63), (1.895, 6.877, -6.645), 9.75, (-0.05, 0.705, -0.707)),
         ((181, 95), (5.673, 3.457, -6.869), 9.556, (0.312, 0.362, -0.878)),
         ((217, 127), (8.347, 0.029, -4.299), 9.389, (0.679, 0.003, -0.734)),
         ((41, 128), (-8.944, -0.061, -4.989), 10.242, (-0.987, -0.006, -0.159)),
         ((152, 128), (2.885, -0.051, -9.317), 9.754, (-0.049, -0.005, -0.999))]
for (x, y), p_camera, dist, direction in karma:
    hit = layers["P"][y, x]
    assert layers["C"][y, x, 3] > 0.9, ("not on a sphere", x, y)
    # consistent with the position pass: the camera space is the turn undone, z toward the viewer
    assert np.allclose(layers["P_camera"][y, x], TO_CAMERA @ (hit - EYE), atol=2e-3), (x, y, layers["P_camera"][y, x], hit)
    assert np.allclose(layers["P_camera"][y, x], p_camera, atol=0.06), (x, y, layers["P_camera"][y, x], p_camera)
    assert abs(layers["hitdist"][y, x, 0] - dist) < 0.06 and abs(layers["hitdist"][y, x, 0] - np.linalg.norm(hit - EYE)) < 0.01, (x, y)
    assert np.allclose(layers["raydirection"][y, x], direction, atol=0.01), (x, y, layers["raydirection"][y, x], direction)
    assert np.allclose(layers["rayorigin"][y, x], EYE, atol=1e-4), (x, y, layers["rayorigin"][y, x])
assert np.allclose(layers["P_camera"][2, 2], 0) and np.allclose(layers["raydirection"][2, 2], 0), "nothing hit"
print("M07_aov_camera_pano OK")
