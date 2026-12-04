# hython check: the top edge of a subdivided cube seen close up (480 px per unit) while it moves 0.2 units over the shutter (see
# scene.usda). Moved by its points it is diced by Cycles at every motion step (core patch 0026), as finely as the camera needs, so
# it gives the picture of the same cube moved by a transform (diced by Cycles, still in object space) within the noise. A fixed
# refinement (primvars:cycles:object:subd_motion_level 3, what 1.16 did by default) shows its facets on the silhouette and in the
# shading. Karma 22 dices on its own: its silhouette is compared column by column.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import numpy as np
import OpenImageIO as oiio
import variant

RENDERER = os.environ.get("RENDERER", "HdHouCyclesPlugin")


def pixels(img):
    return img.get_pixels(oiio.FLOAT)[:, :, :4]


def silhouette(a):
    """Per column, the height of the cube in pixels (the sum of the alpha down the column)."""
    return a[:, :, 3].sum(axis=0)


points = pixels(oiio.ImageBuf(sys.argv[1]))
transform = pixels(variant.render(HERE, "", "transform", renderer=RENDERER, frame=2, prims='''
over "World"
{
    over "byPoints" (active = false)
    {
    }

    over "byTransform" (active = true)
    {
    }
}
''')[0])
level3 = pixels(variant.render(HERE, "", "level3", renderer=RENDERER, frame=2, prims='''
over "World"
{
    over "byPoints"
    {
        int primvars:cycles:object:subd_motion_level = 3
    }
}
''')[0])
path = os.path.join(HERE, "karma_silhouette.txt")
if RENDERER != "HdHouCyclesPlugin":
    np.savetxt(path, silhouette(points), fmt="%.3f")
    print("wrote", path)
    sys.exit(0)

diced = np.abs(points - transform).mean()
fixed = np.abs(level3 - transform).mean()
edge = np.abs(silhouette(points) - silhouette(transform)).max()
edge3 = np.abs(silhouette(level3) - silhouette(transform)).max()
karma = np.abs(silhouette(points) - np.loadtxt(path)).max()
print(f"moved by points against moved by a transform: mean difference {diced:.4f}, silhouette within {edge:.2f} px; "
      f"refined at level 3: {fixed:.4f}, {edge3:.2f} px; Karma 22's silhouette within {karma:.2f} px")
assert 0.05 < points[:, :, 3].mean() < 0.95, "the edge is not in the frame"
assert diced < 0.006 and edge < 0.6, "the diced surface that moves differs from the still one"
assert fixed > 2 * diced and edge3 > 1.0, "level 3 should show its facets (is the test still sensitive?)"
assert karma < 1.5, "Karma's silhouette"
print("M06_motionblur_subd_adaptive OK")
