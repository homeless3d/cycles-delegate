# SPDX-License-Identifier: Apache-2.0
"""Exports the cooked geometry of Houdini objects (or SOPs) of a .hip file to one USD file through Solaris, the way a production
asset reaches husk: a SOP Import LOP per node and a USD ROP that flattens the stage. For the hair and feathers QA campaign
; the asset stays outside the repository.

    hython tools/hip_to_usd.py <file.hip> <out.usd[c]> <node> [<node>...] [--frame F] [--frames F1 F2] [--remap old=new]

A node is an object (/obj/fur: its display SOP, with the object's transform) or a SOP. --frames writes a time sample per frame
(deformation blur). --remap replaces a string in every file parameter (a file of an older Houdini's help: /opt/hfs17.0=/opt/hfs21.0).
A non-commercial file (.hipnc) puts Houdini in non-commercial mode, and its USD comes out as such (.usdnc), as Houdini decides.
"""
import argparse
import os
import sys

import hou


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hip")
    ap.add_argument("out")
    ap.add_argument("nodes", nargs="+")
    ap.add_argument("--frame", type=float, default=1.0)
    ap.add_argument("--frames", type=float, nargs=2)
    ap.add_argument("--remap", action="append", default=[])
    a = ap.parse_args()
    try:
        hou.hipFile.load(a.hip, suppress_save_prompt=True, ignore_load_warnings=True)
    except hou.LoadWarning as e:
        print("load warning:", str(e)[:400], file=sys.stderr)
    for remap in a.remap:
        old, new = remap.split("=", 1)
        for node in hou.node("/obj").allSubChildren():
            for parm in node.parms():
                if parm.parmTemplate().type() == hou.parmTemplateType.String and not parm.keyframes():
                    try:
                        value = parm.unexpandedString()
                    except hou.OperationFailed:
                        continue
                    if old in value:
                        parm.set(value.replace(old, new))
    stage = hou.node("/stage")
    merge = stage.createNode("merge")
    for path in a.nodes:
        node = hou.node(path)
        if node is None:
            sys.exit(f"no node {path}")
        imp = stage.createNode("sopimport", node.name().replace(":", "_"))
        imp.parm("soppath").set(node.path())
        imp.parm("primpath").set("/" + node.name().replace(":", "_"))
        merge.setNextInput(imp)
    rop = stage.createNode("usd_rop")
    rop.setInput(0, merge)
    rop.parm("lopoutput").set(os.path.abspath(a.out))
    if rop.parm("savestyle"):
        rop.parm("savestyle").set("flattenstage")
    if a.frames:
        rop.parm("trange").set(1)
        rop.parmTuple("f").deleteAllKeyframes()
        rop.parmTuple("f").set((a.frames[0], a.frames[1], 1))
    else:
        hou.setFrame(a.frame)
        rop.parm("trange").set(0)
    rop.render()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
