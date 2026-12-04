# hython check: a real Houdini Procedural: Feather (scene.usda + feather.usdc; tools/make_m9_procedural_scenes.py). husk runs it before the
# render for any delegate (its SOP graph needs the KineFX package: tests/run_test.sh adds it), so the delegate gets the barbs as curves of the
# three feathers, deformed by the animated deformers (up 0.5, turned 20 degrees about z). The groom and the deformers are hidden: without the
# procedural the image is empty, without the deformation the feathers stand upright 0.5 lower.
# Karma 22 (default samples; Karma 21 gives the same image): the covered pixels (alpha > 0.5) after an opening by one pixel (which drops the
# bare shafts, a pixel wide: their width is 0 in the procedural's output and the two renderers draw them differently), as runs of columns
# per row from row KARMA_FIRST; coverage (sum of alpha) 5781, mean colour 0.209. Cycles: IoU of the opened masks 0.93 (Karma's pixel filter
# is wider, as in the other scenes), alpha sum 5314, colour 0.208.
import sys

import numpy as np
import OpenImageIO as oiio

KARMA_FIRST = 0
KARMA = [
    [[122,134]], [[121,135]], [[121,137]], [[121,137]], [[121,138]], [[121,139]], [[121,140]], [[121,142]], [[120,142]], [[120,143]],
    [[78,80],[120,143]], [[78,82],[120,144]], [[78,83],[120,146]], [[77,85],[120,146]], [[77,86],[120,146]], [[77,88],[120,147]],
    [[76,88],[120,147]], [[76,90],[120,148]], [[76,90],[120,149]], [[76,92],[120,149]], [[76,93],[120,150]], [[76,93],[120,150]],
    [[75,95],[120,151]], [[75,95],[120,151]], [[75,97],[120,151]], [[76,97],[121,152]], [[75,98],[121,152]],
    [[33,37],[75,98],[121,153]], [[33,39],[75,99],[121,153]], [[32,39],[75,100],[121,153]], [[32,41],[75,101],[122,154]],
    [[32,41],[75,102],[122,154]], [[32,43],[75,102],[122,155]], [[31,44],[75,103],[122,155]], [[31,45],[75,103],[123,155]],
    [[31,46],[75,104],[123,156]], [[31,47],[75,104],[123,156]], [[31,48],[75,105],[123,156]], [[31,49],[75,105],[123,156]],
    [[30,50],[75,106],[123,156]], [[30,51],[75,107],[124,157]], [[30,51],[75,107],[125,157]], [[30,52],[76,107],[125,157]],
    [[30,53],[76,108],[125,157]], [[30,54],[76,108],[126,157]], [[30,55],[76,108],[126,157]], [[30,55],[77,109],[127,157]],
    [[30,56],[77,109],[127,157]], [[30,56],[77,110],[128,158]], [[30,58],[77,110],[128,158]], [[30,58],[77,110],[129,158]],
    [[30,58],[77,110],[130,158]], [[30,59],[78,111],[130,158]], [[30,60],[78,111],[131,158]], [[30,60],[78,111],[131,158]],
    [[30,61],[79,111],[132,158]], [[30,61],[79,111],[133,158]], [[30,62],[80,112],[133,157]], [[30,62],[80,112],[134,158]],
    [[30,62],[80,112],[135,158]], [[31,63],[80,112],[136,158]], [[31,63],[81,112],[136,158]], [[31,63],[81,112],[138,157]],
    [[31,63],[82,112],[138,157]], [[31,64],[83,112],[140,157]], [[31,65],[83,112],[140,156]], [[32,65],[84,113],[141,154]],
    [[32,65],[84,113],[142,151]], [[32,66],[84,113],[143,147]], [[33,66],[85,113],[144,146]], [[33,66],[86,113]], [[33,66],[87,113]],
    [[34,67],[88,113]], [[34,67],[88,113]], [[34,67],[89,112]], [[35,67],[89,112]], [[35,67],[90,112]], [[35,67],[91,112]],
    [[36,67],[92,112]], [[36,67],[93,112]], [[37,67],[93,112]], [[38,67],[95,111]], [[38,67],[95,109]], [[38,67],[96,108]],
    [[39,67],[98,104]], [[39,67],[98,102]], [[41,67]], [[41,67]], [[42,67]], [[43,67]], [[43,67]], [[44,67]], [[45,67]], [[45,67]],
    [[47,67]], [[47,67]], [[48,67]], [[49,67]], [[50,66]], [[51,64]], [[51,61]], [[53,58]], [[54,56]]]


def opened(mask):
    def apply(a, op):
        p = np.pad(a, 1)
        out = a.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                out = op(out, p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx])
        return out
    return apply(apply(mask, np.logical_and), np.logical_or)


img = oiio.ImageBuf(sys.argv[1]).get_pixels(oiio.FLOAT)
assert img.shape[:2] == (128, 192)
alpha = float(img[..., 3].sum())
assert 0.85 * 5781 < alpha < 1.05 * 5781, f"coverage {alpha}, Karma 22 5781"
covered = img[..., 3] > 0.5
colour = img[covered, :3].mean(axis=0)
assert abs(colour[0] - 0.209) < 0.02 and colour.max() - colour.min() < 0.005, f"mean colour {colour}, Karma 22 0.209"
karma = np.zeros((128, 192), bool)
for k, row in enumerate(KARMA):
    for x0, x1 in row:
        karma[KARMA_FIRST + k, x0:x1 + 1] = True
ours = opened(covered)
iou = (ours & karma).sum() / (ours | karma).sum()
assert iou > 0.88, f"IoU with Karma 22's feathers {iou:.3f}"
print(f"M09_feather_procedural OK (IoU {iou:.3f} with Karma 22, coverage {alpha:.0f})")
