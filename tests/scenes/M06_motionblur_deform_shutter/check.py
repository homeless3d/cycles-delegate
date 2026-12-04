# hython check: deformation blur with an off-centre shutter (frames 1.75 to 2.75) and point samples
# at uneven times (frames 1, 2.25 and 3: the edge at x = 0, 2, 4). The alpha of every pixel of
# the middle row is compared with the analytic coverage (tests/motion_common.py): the fraction of
# the shutter during which the edge is beyond the pixel.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import motion_common
motion_common.check("M06_motionblur_deform_shutter", sys.argv[0].replace("check.py", "scene.usda"), sys.argv[1], karma_extent=(63, 148))
