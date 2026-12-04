"""hython check of the native Cycles shader nodes (M4b): the VOP types exist and are masked for Cycles builders only, the
"Cycles Material Builder" tool builds a network that cooks to a Cycles material, and every node type can be created
and authored as `cycles:<node>` with the Cycles socket names. Run by tests/run_ui_test.sh (needs HOUDINI_PATH on the install)."""
import os
import xml.etree.ElementTree as ET

import hou
import voptoolutils

root = os.environ["HOUDINI_PATH"].split(";")[0]
cat = hou.vopNodeTypeCategory().nodeTypes()
types = sorted(n for n in cat if n.startswith("cycles_"))
assert len(types) >= 80, f"{len(types)} cycles_* VOP types"
for name in ("cycles_principled_bsdf", "cycles_mix_closure", "cycles_noise_texture", "cycles_rgb_ramp", "cycles_image_texture",
             "cycles_math", "cycles_volume_scatter" if "cycles_volume_scatter" in cat else "cycles_scatter_volume"):
    assert name in cat, name
for n in types:
    t = cat[n]
    assert t.renderMask() == "cycles" and t.vopnetMask() == "cycles", (n, t.renderMask(), t.vopnetMask())

# Tab menu: Cycles nodes only in the Cycles builder, never in the Karma / MaterialX ones
assert "cycles" not in voptoolutils.KARMAMTLX_TAB_MASK.split() and "cycles" not in voptoolutils.MTLX_TAB_MASK.split()
tools = hou.shelves.tools()
assert "vop_cyclesbuilder" in tools and "vop_cycles_principled_bsdf" in tools
assert "Cycles/Shader" in tools["vop_cycles_principled_bsdf"].toolMenuLocations()

# The builder tool: run its script against a Material Library
shelf = ET.parse(os.path.join(root, "toolbar", "HdHouCycles.shelf")).getroot().find("tool/script").text
stage = hou.node("/stage")
matlib = stage.createNode("materiallibrary", "cycles_matlib")
voptoolutils.genericTool = lambda kwargs, t, name: matlib.createNode("subnet", name)
exec(shelf, {"kwargs": {}})
builder = matlib.node("cyclesmaterial")
assert builder.parm("shader_rendercontextname").eval() == "cycles" and builder.parm("tabmenumask").eval().split()[0] == "cycles"
assert {c.name() for c in builder.children()} >= {"principled_bsdf", "surface_output", "displacement_output", "volume_output"}

# Every node type: creatable, with an output named like the Cycles socket
for n in types:
    node = builder.createNode(n)
    assert node.outputNames(), n
    node.destroy()

# Author a small network: enum token, changed values only, ramp, closure wiring, terminal per signature
pb = builder.node("principled_bsdf")
pb.parm("distribution").set("ggx")
pb.parm("roughness").set(0.25)
noise = builder.createNode("cycles_noise_texture", "noise")
noise.parm("scale").set(7.0)
noise.parm("type").set("multifractal")
pb.setInput(pb.inputIndex("base_color"), noise, noise.outputIndex("color"))
vol = builder.createNode("cycles_emission", "glow")
vol.parm("signature").set("volume")
builder.node("volume_output").setInput(0, vol, 0)
matlib.parm("materials").set(1)
matlib.parm("matnode1").set("cyclesmaterial")
matlib.parm("matpath1").set("cyclesmaterial")
matlib.parm("matpathprefix").set("/materials/")
matlib.cook(force=True)
assert not matlib.errors(), matlib.errors()
text = matlib.stage().Flatten().ExportToString()
for needle in ('token outputs:cycles:surface.connect = </materials/cyclesmaterial/principled_bsdf.outputs:BSDF>',
               'token outputs:cycles:volume.connect = </materials/cyclesmaterial/glow.outputs:emission>',
               'uniform token info:id = "cycles:principled_bsdf"', 'uniform token info:id = "cycles:noise_texture"',
               'uniform token info:id = "cycles:emission"', 'float inputs:roughness = 0.25', 'token inputs:type = "multifractal"',
               'color3f inputs:base_color.connect = </materials/cyclesmaterial/noise.outputs:color>', 'float inputs:scale = 7',
               'token outputs:surface.connect'):  # the last one: the USD preview surface Karma and Storm show
    assert needle in text or needle.replace("token ", "") in text, needle
assert 'inputs:distribution' not in text or '"ggx"' in text  # authored only if it differs from the default
print("cycles nodes UI OK (%d node types)" % len(types))
