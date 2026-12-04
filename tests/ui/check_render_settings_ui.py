# hython check: the Cycles Render Settings UI. Run with HOUDINI_PATH pointing at an install tree:
#   hython tests/ui/check_render_settings_ui.py [install/hfsNN]
# - the encoded parameter names in the generated .ds files match hou.text.encodeParm,
# - the Render Settings LOP gets a "Cycles" folder holding every setting of src/houdini/settings.json,
# - setting a value and its control authors the attribute on the RenderSettings prim with the right type,
# - both renderer plugins are listed under their labels, and each one's Viewport .ds has its own defaults.
import json
import os
import sys

import hou

root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(root, "tools"))
import gen_settings_ds as gen  # noqa: E402

groups = json.load(open(os.path.join(root, "src/houdini/settings.json")))["groups"]
settings = groups["Global"]["settings"]

for s in [s for g in groups.values() for s in g["settings"]]:
    assert gen.encode_parm(s["attr"]) == hou.text.encodeParm(s["attr"]), s["attr"]
    assert gen.control_name(s["attr"]) == hou.text.encodeParm(s["attr"] + "_control"), s["attr"]
print("encoding OK")

# Both renderers, under the labels of the menus, each with the defaults settings.json gives it in its Viewport .ds
data = json.load(open(os.path.join(root, "src/houdini/settings.json")))
names, labels = hou.lop.availableRendererNames(), hou.lop.availableRendererLabels()
listed = dict(zip(names, labels))
for renderer, variant in gen.variants(data).items():
    assert listed.get(renderer) == variant["label"], (renderer, names, labels)
    path = hou.findFile(f"soho/parameters/{renderer}_Viewport.ds")
    group = hou.ParmTemplateGroup()
    group.setToDialogScript(open(path).read())
    for attr, value in variant["defaults"].items():
        template = group.find(hou.text.encodeParm(attr))
        assert template is not None or not next(s for s in settings if s["attr"] == attr).get("viewport"), (renderer, attr)
        if template is not None:
            default = template.defaultValue()[0]
            default = bool(default) if isinstance(value, bool) else default
            assert default == value, (renderer, attr, default, value)
    print(renderer, "listed as", listed[renderer], "with its Viewport defaults")
assert "Cycles" not in labels, labels
for parent, lop_type in (("/out", "usdrender"), ("/stage", "usdrender_rop")):
    rop = hou.node(parent).createNode(lop_type)
    items = rop.parm("renderer").menuItems()
    assert "HdHouCyclesPlugin" in items and "HdHouCyclesGPUPlugin" in items, (lop_type, items)
print("both renderers in the menu of the USD Render ROP")
# One tab for both, as Karma: a second Global.ds would come out empty, since Houdini skips parameters a node already has
assert hou.findFile("soho/parameters/HdHouCyclesPlugin_Global.ds")
try:
    gpu_global = hou.findFile("soho/parameters/HdHouCyclesGPUPlugin_Global.ds")
except hou.OperationFailed:
    gpu_global = None
assert gpu_global is None, gpu_global

node = hou.node("/stage").createNode("rendersettings")
folder = node.parmTemplateGroup().findFolder("Cycles")
assert folder is not None, "no Cycles folder on the Render Settings LOP"
for s in settings:
    name = hou.text.encodeParm(s["attr"])
    assert node.parm(name) is not None, "missing parm for " + s["attr"]
    assert node.parm(hou.text.encodeParm(s["attr"] + "_control")) is not None, "missing control for " + s["attr"]
print("folder OK:", len(settings), "settings")

# The other groups appear as a Cycles folder on the LOPs that load them. Product has no Cycles setting (husk writes
# the files, nothing of the delegate depends on the product), so there is no HdHouCyclesPlugin_Product.ds.
for group, lop_type in (("Aov", "rendervar"), ("Light", "light"), ("Geometry", "rendergeometrysettings")):
    lop = hou.node("/stage").createNode(lop_type)
    folder = lop.parmTemplateGroup().findFolder("Cycles")
    assert folder is not None, f"no Cycles folder on the {lop_type} LOP ({group})"
    for s in groups[group]["settings"]:
        assert lop.parm(hou.text.encodeParm(s["attr"])) is not None, f"{lop_type}: missing parm for {s['attr']}"
        assert lop.parm(hou.text.encodeParm(s["attr"] + "_control")) is not None, f"{lop_type}: missing control for {s['attr']}"
    print(group, "folder OK on", lop_type, "LOP:", len(groups[group]["settings"]), "settings")

# a value authored on a Render Var and on a Light reaches the prim with the right type
var = hou.node("/stage").createNode("rendervar")
var.parm(hou.text.encodeParm("driver:parameters:aov:cycles:cryptomatterank_control")).set("set")
var.parm(hou.text.encodeParm("driver:parameters:aov:cycles:cryptomatterank")).set(8)
prim = var.stage().GetPrimAtPath(var.evalParm("primpath")) if var.parm("primpath") else None
attr = prim.GetAttribute("driver:parameters:aov:cycles:cryptomatterank") if prim else None
assert attr and attr.Get() == 8, "cryptomatterank not authored on the render var"
print("authored", attr.GetName(), attr.GetTypeName(), attr.Get())

# Cycles light settings (and the Karma names the delegate reads as aliases) are authored on the light prim with their types
light = hou.node("/stage").createNode("light")
light_checks = {"inputs:cycles:light:single_sided": (False, "bool"), "inputs:cycles:light:spread": (0.5, "float"),
                "inputs:cycles:light:max_bounces": (4, "int"), "inputs:cycles:light:rect_texture_flip": ("Flip XY", "string")}
for attr, (value, _) in light_checks.items():
    light.parm(hou.text.encodeParm(attr + "_control")).set("set")
    light.parm(hou.text.encodeParm(attr)).set(value)
light_prim = light.stage().GetPrimAtPath(light.evalParm("primpath")) if light.parm("primpath") else None
for attr, (value, usd_type) in light_checks.items():
    a = light_prim.GetAttribute(attr) if light_prim else None
    assert a and a.HasAuthoredValue(), "not authored on the light: " + attr
    assert a.Get() == value and str(a.GetTypeName()) == usd_type, (attr, a.Get(), a.GetTypeName())
    print("authored", attr, a.GetTypeName(), a.Get())

# The M9 object properties on the Render Geometry Settings LOP: the visibility expression is a string that keeps its text
# field (menureplace), the others are a menu, a float and an int. Authored with their types.
sphere = hou.node("/stage").createNode("sphere")
geo = hou.node("/stage").createNode("rendergeometrysettings")
geo.setInput(0, sphere)
geo.parm("primpattern").set(sphere.evalParm("primpath"))
vis_name = hou.text.encodeParm("primvars:cycles:object:rendervisibility")
vis_template = geo.parm(vis_name).parmTemplate()
assert vis_template.type() == hou.parmTemplateType.String, vis_template.type()
assert "primary|shadow" in vis_template.menuItems(), "the visibility menu does not offer primary|shadow"
assert vis_template.menuType() == hou.menuType.StringReplace, vis_template.menuType()
geo_checks = {"primvars:cycles:object:rendervisibility": ("primary|shadow", "string"),
              "primvars:cycles:object:holdout_mode": ("shadow_catcher", "string"),
              "primvars:cycles:object:width_scale": (2.0, "float"), "primvars:cycles:object:curve_basis": ("bspline", "string"),
              "primvars:cycles:object:curve_samples": (5, "int")}
for attr, (value, _) in geo_checks.items():
    geo.parm(hou.text.encodeParm(attr + "_control")).set("set")
    geo.parm(hou.text.encodeParm(attr)).set(value)
geo_prim = geo.stage().GetPrimAtPath(sphere.evalParm("primpath"))
assert geo_prim.IsValid(), "no sphere prim under the Render Geometry Settings LOP"
for attr, (value, usd_type) in geo_checks.items():
    a = geo_prim.GetAttribute(attr) if geo_prim else None
    assert a and a.HasAuthoredValue(), "not authored on the geometry settings prim: " + attr
    assert a.Get() == value and str(a.GetTypeName()) == usd_type, (attr, a.Get(), a.GetTypeName())
    print("authored", attr, a.GetTypeName(), a.Get())

# Global toggle of M9
node.parm(hou.text.encodeParm("cycles:samples_control")).set("set")
node.parm(hou.text.encodeParm("cycles:samples")).set(7)
node.parm(hou.text.encodeParm("cycles:camera:panorama_type_control")).set("set")
node.parm(hou.text.encodeParm("cycles:camera:panorama_type")).set("fisheye_equidistant")
node.parm(hou.text.encodeParm("cycles:camera:fisheye_fov_control")).set("set")
node.parm(hou.text.encodeParm("cycles:camera:fisheye_fov")).set(200.0)
node.parm(hou.text.encodeParm("threads_control")).set("set")
node.parm(hou.text.encodeParm("threads")).set(2)
node.parm(hou.text.encodeParm("cycles:shadow_catcher_alpha_control")).set("set")
node.parm(hou.text.encodeParm("cycles:shadow_catcher_alpha")).set(1)
stage = node.stage()
prim = stage.GetPrimAtPath(node.evalParm("primpath") if node.parm("primpath") else "/Render/rendersettings")
assert prim.IsValid(), "no RenderSettings prim"
checks = {"cycles:shadow_catcher_alpha": True, "cycles:samples": 7, "cycles:camera:panorama_type": "fisheye_equidistant",
          "cycles:camera:fisheye_fov": 200.0, "threads": 2}
for attr, expected in checks.items():
    a = prim.GetAttribute(attr)
    assert a and a.HasAuthoredValue(), "not authored: " + attr
    assert a.Get() == expected, (attr, a.Get(), expected)
    print("authored", attr, a.GetTypeName(), a.Get())
unset = prim.GetAttribute("cycles:camera:latitude_min")
assert not (unset and unset.HasAuthoredValue()), "an untouched setting was authored"
print("render_settings_ui OK")
