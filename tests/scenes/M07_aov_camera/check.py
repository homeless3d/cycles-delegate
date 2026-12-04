# hython check: Karma's utility AOVs that depend on the camera and the geometry, on a perspective camera at z = 12
# (36 mm film and lens: 5.333 px per unit on z = 0). Every expected value is analytic and was also measured with Karma 21
# and 22 on this scene (P_camera, Ng, N_camera, facing ratios, hit distance, ray origin and direction agree within
# 0.01 in the pixels below; Karma's sphere and its face ids are random per sample, so the sphere is not checked).
#   element / primid: the face of the prim: 0..3 on the mesh `row`, 0 on the single-face prims (Karma 22: the same)
#   hdinst: the instance of the instancer (0, 1, 2), 0 for what is not instanced
#   hdprim: Hydra's index of the prim: Karma 22 gives 1 for `tilt` and 2 for `row`
#   cputime: Cycles does not time pixels, the AOV is the render's CPU seconds shared out by sample count (approximate)
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import numpy as np
from exrlayers import read_layers

layers, channels = read_layers(sys.argv[1])
want = ["C", "P", "P_camera", "N", "Ng", "N_camera", "Ng_camera", "Facingratio_N", "Facingratio_Ng", "element", "primid",
        "hdinst", "hdprim", "hitdist", "rayorigin", "raydirection", "cputime"]
assert list(layers) == want, list(layers)
assert channels["P_camera"] == ["P_camera.x", "P_camera.y", "P_camera.z"] and channels["hitdist"] == ["hitdist.Z"], channels

EYE = np.array([0.0, 0.0, 12.0])
flat = {"el0": (16, 31), "el1": (27, 31), "el3": (48, 31), "i0": (8, 53), "i1": (19, 53), "i2": (29, 53), "other": (43, 53)}
tilt = (48, 16)

def at(name, p):
    return layers[name][p[1], p[0]]

def close(got, expect, tol, label):
    assert np.allclose(got, expect, atol=tol), f"{label}: got {got}, expected {expect}"

for name, p in list(flat.items()) + [("tilt", tilt)]:
    px, py = p
    hit = at("P", p)  # world position (checked in M07_aov_basic)
    if name != "tilt":
        close(hit, ((px + 0.5 - 32) / 5.3333, (32 - py - 0.5) / 5.3333, 0.0), 0.02, name + " P")
    to_hit = hit - EYE
    dist = np.linalg.norm(to_hit)
    direction = to_hit / dist
    close(at("P_camera", p), (hit[0], hit[1], hit[2] - 12.0), 1e-3, name + " P_camera")
    close(at("hitdist", p), dist, 1e-3, name + " hitdist")
    close(at("rayorigin", p), EYE, 1e-3, name + " ray origin")
    close(at("raydirection", p), direction, 1e-3, name + " ray direction")
    normal = (0, 0, 1)  # the shading normal of every one of them
    geometric = (-0.4472136, 0, 0.8944272) if name == "tilt" else (0, 0, 1)
    close(at("N", p), normal, 1e-3, name + " N")
    close(at("N_camera", p), normal, 1e-3, name + " N_camera")  # the camera is not rotated
    close(at("Ng", p), geometric, 1e-3, name + " Ng")
    close(at("Ng_camera", p), geometric, 1e-3, name + " Ng_camera")
    close(at("Facingratio_N", p), abs(np.dot(normal, direction)), 1e-3, name + " facing ratio N")
    close(at("Facingratio_Ng", p), abs(np.dot(geometric, direction)), 1e-3, name + " facing ratio Ng")

# the normal forced to +z on a tilted quad: the two facing ratios differ (Karma: 0.9427 and 0.9518)
assert abs(at("Facingratio_N", tilt)[0] - 0.9427) < 0.003 and abs(at("Facingratio_Ng", tilt)[0] - 0.9518) < 0.003

for name, element in (("el0", 0), ("el1", 1), ("el3", 3), ("i0", 0), ("other", 0), ("tilt", 0)):
    p = flat.get(name, tilt)
    assert at("element", p)[0] == element and at("primid", p)[0] == element, (name, at("element", p), at("primid", p))
for name, instance in (("i0", 0), ("i1", 1), ("i2", 2), ("el0", 0), ("tilt", 0)):
    p = flat.get(name, tilt)
    assert at("hdinst", p)[0] == instance, (name, at("hdinst", p))
assert at("hdprim", tilt)[0] == 1 and at("hdprim", flat["el0"])[0] == 2 and at("hdprim", flat["i0"])[0] == at("hdprim", flat["i2"])[0]
assert at("hdprim", flat["other"])[0] not in (1, 2)

# nothing hit: 0 on the camera AOVs
for name in ("P_camera", "N_camera", "Ng", "Ng_camera", "hitdist", "rayorigin", "raydirection", "Facingratio_N"):
    assert np.allclose(at(name, (2, 2)), 0.0), name
cpu = layers["cputime"][..., 0]
assert cpu[31, 16] > 0 and cpu.sum() > 0, "CPU time"
print("M07_aov_camera OK")
