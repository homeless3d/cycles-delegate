# hython check: the motion vector AOV (Karma's `ray:motionvector`). A 4 x 4 quad slides 1 unit in +x and
# 0.5 up per frame, 4 px per unit: Karma writes the move to the next frame in pixels, (4, 2, 0), y up.
# Measured with Karma on this scene: (4, 2, 0) on the quad and 0 elsewhere. Motion blur stays on: M07_motion_blur_vectors.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
mv, color = layers["motionvectors"], layers["C"]
assert channels["motionvectors"] == ["motionvectors.x", "motionvectors.y", "motionvectors.z"], channels
assert np.allclose(mv[16, 16], (4, 2, 0), atol=0.05), mv[16, 16]
assert np.allclose(mv[10:22, 10:22].reshape(-1, 3), (4, 2, 0), atol=0.05)
assert np.allclose(mv[2, 2], 0, atol=1e-3) and color[2, 2, 3] == 0, "background must have no motion"
assert color[16, 16, 3] == 1.0 and np.allclose(color[16, 16, :3], 0.25, atol=0.01), color[16, 16]
print("M07_aov_motion OK")
