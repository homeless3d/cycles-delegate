# hython check: a real Houdini Procedural: Crowd (scene.usda; tools/make_m9_procedural_scenes.py). husk runs it before the render for any
# delegate. Three agents 3 units (48 px) apart: a box captured by a three-joint skeleton whose upper half is turned -90 degrees about z, an
# L lying to the right (the proximity capture blends the bend). Probe pixels read on Karma 22's image (this scene, 16 spp): alpha 1 on the
# lower leg and on the turned upper half, 0 above the lower leg (where the unposed box would stand) and right of it below the bend. The
# covered area is 2.41 square units in Karma and 1.74 in Cycles: the same shapes, Karma's alpha about one pixel wider at every edge.
# Houdini 21's procedural bakes the agents into meshes; Houdini 22's leaves them as UsdSkel (Bake Skinning for Prototype Agents off), which
# Hydra skins with an ExtComputation that the delegate evaluates. The second render, with `--allowed-procedurals none`, is UsdSkel alone in
# both versions: the same image (Karma 22 too, area 2.41).
import os
import subprocess
import sys
import OpenImageIO as oiio

HERE = os.path.dirname(os.path.abspath(__file__))


def check(img, label):
    assert (img.spec().width, img.spec().height) == (192, 128)
    for k in range(3):
        dx = 48 * k
        for name, (px, py), want in (("lower leg", (43, 56), 1), ("turned upper half", (60, 46), 1),
                                     ("above the lower leg", (43, 36), 0), ("below the turned half", (60, 58), 0)):
            a = img.getpixel(px + dx, py)[3]
            assert abs(a - want) < 0.05, f"{label}: agent {k}, {name} ({px + dx}, {py}): alpha {a:.2f}, Karma {want}"
    area = sum(img.getpixel(x, y)[3] for x in range(192) for y in range(128)) / 256
    assert 1.5 < area < 2.6, f"{label}: covered area {area:.2f}"
    print(f"{label}: OK (area {area:.2f}; Karma 2.41)")


check(oiio.ImageBuf(sys.argv[1]), "procedural")
out_dir = os.path.join(HERE, "..", "..", "out", os.path.basename(HERE), "variants")
os.makedirs(out_dir, exist_ok=True)
exr = os.path.join(out_dir, "usdskel.exr")
if os.path.exists(exr):
    os.remove(exr)
proc = subprocess.run(["husk", "-f", "1", "--renderer", "HdHouCyclesPlugin", "--allowed-procedurals", "none", "-o", exr,
                       os.path.join(HERE, "scene.usda")], capture_output=True, text=True)
assert proc.returncode == 0 and os.path.exists(exr), proc.stdout + proc.stderr
check(oiio.ImageBuf(exr), "UsdSkel without the procedural")
print("M09_crowd_procedural OK")
