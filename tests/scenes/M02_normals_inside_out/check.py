# hython check: closed meshes wound inside out render like the same meshes wound outwards (scene.usda; tools/make_inside_out_scene.py).
# Each inside-out object is compared with its outward twin 48 px to the right: mean |difference| / mean of the twin, inside both.
# Measured with Karma 22 (32 spp): sphere 0.035, cube 0.017; mean inside-out / outward 0.986 and 0.996. The delegate: 0.029 and
# 0.005; before it turned inside-out meshes round, 0.095 and 0.389 (flat facets: the normals, pointing against the winding,
# were replaced by the face normal).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
from exrlayers import read_layers

C = read_layers(sys.argv[1])[0]["C"]
cols = [C[:, c - 24:c + 24] for c in (24, 72, 120, 168)]
for name, i, j, limit in (("sphere", 0, 1, 0.06), ("cube", 2, 3, 0.04)):
    a, b = cols[i], cols[j]
    both = (a[..., 3] > 0.5) & (b[..., 3] > 0.5)
    assert both.sum() > 0.9 * (b[..., 3] > 0.5).sum(), f"{name}: the silhouettes differ"
    mean = b[..., 0][both].mean()
    diff = abs(a[..., 0] - b[..., 0])[both].mean() / mean
    ratio = a[..., 0][both].mean() / mean
    assert diff < limit, f"{name} inside out differs from its outward twin by {diff:.3f}, Karma 22 {0.035 if i == 0 else 0.017}"
    assert abs(ratio - 1) < 0.03, f"{name} inside out / outward {ratio:.3f}, Karma 22 {0.986 if i == 0 else 0.996}"
print("M02_normals_inside_out OK")
