# hython check: per-object motion blur of point instances. A square instanced by a PointInstancer goes out and back (x = -3, 0, -3 at
# frames 1.5, 2, 2.5) over a shutter of one frame centred on frame 2. On Karma 22:
#  - the instancer's Enable Motion Blur off keeps the instances at the frame (sharp); the prototype's own switch does not touch instance motion;
#  - Instance Motion Samples (primvars:karma:object:instance_samples, on the instancer; xformsamples there is refused) take that many samples
#    spread uniformly over the shutter: 2 are open and close only (the peak at the frame is missed), 3 catch it, 1 is the frame itself;
#  - without it Karma takes 2 samples (39..57 here), and so does the delegate with Match Karma Motion Blur on (the default). With it off
#    the delegate takes the stage's samples instead, which is the same for motion that is linear over the shutter and keeps the peak
#    otherwise (i_stage, i_proto_off: 41..102, checked on a variant).
# Cycles-specific names (primvars:cycles:object:mblur / instance_samples) are what Karma's would do, which Karma does not read.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import motion_common
import OpenImageIO as oiio

sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import variant

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == (192, 288)
rows = {
    "i_stage": (39, 56),
    "i_off": (87, 105),
    "i_proto_off": (39, 56),
    "i_n2": (39, 56),
    "i_n3": (41, 103),
    "i_n1": (87, 104),
    "i_n3_off": (86, 104),
    "i_n2_cycles": (39, 56),
    "i_off_cycles": (87, 105),
}
motion_common.check_rows("M06_motionblur_instances", img, 8.0, rows)
if os.environ.get("RENDERER", "HdHouCyclesPlugin") == "HdHouCyclesPlugin":
    own, _, _ = variant.render(HERE, "bool cycles:motion_blur_karma = 0", "cycles_way", frame=2)
    rows.update({"i_stage": (41, 102), "i_proto_off": (41, 102)})
    motion_common.check_rows("M06_motionblur_instances (Cycles' way)", own, 8.0, rows)
print("M06_motionblur_instances OK")
