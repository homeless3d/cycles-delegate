# hython check: deformation blur from `points` samples. A quad's left edge stays at x=-2 and its
# right edge moves 0 -> 1 -> 4 at frames 1, 2, 3; the shutter spans frames 1.5 to 2.5, so the edge
# goes 0.5 -> 1 -> 2.5 (piecewise linear, break at the frame itself). The alpha of every pixel of
# the middle row is compared with the analytic coverage (tests/motion_common.py): the fraction of
# the shutter during which the edge is beyond the pixel.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import motion_common
motion_common.check("M06_motionblur_deform", sys.argv[0].replace("check.py", "scene.usda"), sys.argv[1], karma_extent=(63, 135))
