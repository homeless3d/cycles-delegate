# hython check: the ambient occlusion AOV (Karma's raw `AO`) on a floor with a wall at x = 0 (4 px per unit,
# seen edge-on). The values below are the means of rows 4..27 of Karma's AO on this scene (Karma's AO is
# noisy at its default samples, so means over rows); Cycles' AO pass must follow the same profile within 0.07.
# It also checks the physics: 0.5 right at the wall (half of the sky is hidden), rising away from it.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

layers, _ = read_layers(sys.argv[1])
ao = layers["AO"][4:28, :, :].mean(axis=0)  # (width, 3)
assert abs(ao[:, 0] - ao[:, 1]).max() < 1e-4, "AO is grey"
karma = {2: 0.85, 6: 0.80, 10: 0.73, 14: 0.54, 15: 0.54, 16: 0.51, 17: 0.55, 20: 0.63, 25: 0.79, 29: 0.87}
for column, expect in karma.items():
    assert abs(ao[column, 0] - expect) <= 0.07, f"column {column}: AO {ao[column, 0]:.3f}, Karma {expect}"
assert ao[15:17, 0].max() < 0.58 and ao[0, 0] > 0.8 and ao[31, 0] > 0.8
print("M07_aov_ao OK")
