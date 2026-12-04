# hython check: deformation blur of a subdivision surface (Catmull-Clark, the USD default scheme). A flat two-face grid keeps its
# outline (boundary and corner vertices interpolate): the left edge stays at x=-2 and the right one moves 0 -> 1 -> 4 at frames 1, 2, 3,
# so with the shutter from frame 1.5 to 2.5 the alpha along the middle row is the analytic profile of M06_motionblur_deform
# (tests/motion_common.py). Cycles cannot move the vertices of a subdivision surface it dices itself; the delegate refines a deforming
# one on the CPU and hands over a plain mesh with motion steps. The refinement level is automatic or primvars:cycles:object:subd_motion_level
# (checked at 1 and 4: the outline of a flat grid does not depend on it). Bilinear and Loop meshes (which Karma and the delegate keep as their
# control mesh) blur like plain meshes.
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import motion_common
import variant

SCENE = os.path.join(HERE, "scene.usda")
motion_common.check("M06_motionblur_subd", SCENE, sys.argv[1], karma_extent=(63, 135))
for tag, attr in (("level 1", "int primvars:cycles:object:subd_motion_level = 1 (interpolation = \"constant\")"),
                  ("level 4", "int primvars:cycles:object:subd_motion_level = 4 (interpolation = \"constant\")"),
                  ("bilinear", "uniform token subdivisionScheme = \"bilinear\""),
                  ("loop", "uniform token subdivisionScheme = \"loop\"")):
    prims = f'over "World"\n{{\n    over "stretcher"\n    {{\n        {attr}\n    }}\n}}\n'
    variant.render(HERE, "", tag.replace(" ", "_"), prims=prims, frame=2)
    out = os.path.join(HERE, "..", "..", "out", "M06_motionblur_subd", "variants", tag.replace(" ", "_") + ".exr")
    motion_common.check(f"M06_motionblur_subd, {tag}", SCENE, out)
