#!/usr/bin/env python3
"""Generates the Houdini dialog scripts of the Cycles render delegate from src/houdini/settings.json.

    python3 tools/gen_settings_ds.py            # rewrite src/houdini/soho/parameters/*.ds and src/delegate/variantDefaults.gen.h
    python3 tools/gen_settings_ds.py --check    # exit 1 if the committed files are stale

Houdini's Render Settings LOP calls loputils.addRendererParmFolders(node, 'Global') on creation, which looks
for soho/parameters/<renderer name>_Global.ds on HOUDINI_PATH and adds its parameters as a folder. Parameter
names are USD attribute names run through hou.text.encodeParm; that encoding is reproduced here (':' becomes
U+00B9, then punycode, '-' becomes '_') so no Houdini is needed. tests/render_settings_ui.py checks the
encoding against hou.text.encodeParm.

Each renderer plugin ("variants" in settings.json) gets the .ds files it lists, with its own defaults, and the
delegate gets those same defaults through variantDefaults.gen.h.
"""
import json, re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "houdini" / "settings.json"
OUT = ROOT / "src" / "houdini" / "soho" / "parameters"
HEADER = ROOT / "src" / "delegate" / "variantDefaults.gen.h"
# `string` may also carry a `menu` (written as menureplace); `menu` is a fixed list of strings
USD_TYPE = {"int": "int", "float": "float", "toggle": "bool", "menu": "string", "string": "string"}


def encode_parm(attr):
    if attr.replace("_", "a").isalnum() and not attr[0].isdigit():
        return attr  # plain identifiers are not encoded
    return "xn__" + attr.replace(":", "¹").encode("punycode").decode().replace("-", "_")


def control_name(attr):
    return encode_parm(attr + "_control")


def q(text):
    return json.dumps(text)  # ds strings use the same double-quote escaping


def raw(text):
    return 'R"(' + text + ')"'


def default_text(setting):
    d = setting["default"]
    if setting["type"] == "toggle":
        return "1" if d else "0"
    if setting["type"] in ("menu", "string"):
        return q(d)
    return repr(float(d)) if setting["type"] == "float" else str(int(d))


def parm_blocks(setting, with_control, viewport_scope):
    attr, name = setting["attr"], encode_parm(setting["attr"])
    kind = setting["type"]
    lines = []
    if with_control:
        ctl = control_name(attr)
        lines += [
            "    parm {",
            f"        name    {q(ctl)}",
            f"        label   {q(setting['label'])}",
            "        type    string",
            '        default { "none" }',
            "        menujoin {",
            '            [ "import loputils" ]',
            f'            [ "return loputils.createEditPropertiesControlMenu(kwargs, \'{USD_TYPE[kind]}\')" ]',
            "            language python",
            "        }",
            '        parmtag { "sidefx::look" "icon" }',
            "    }",
        ]
    lines += [
        "    parm {",
        f"        name    {q(name)}",
        f"        label   {q(setting['label'])}",
        f"        type    {'string' if kind == 'menu' else kind}",
        "        size    1",
        f"        parmtag {{ \"spare_category\" {q(setting.get('category', 'Settings'))} }}",
        f"        parmtag {{ \"usdvaluetype\" {q(USD_TYPE[kind])} }}",
    ]
    if viewport_scope:
        lines.append('        parmtag { "uiscope" "viewport" }')
    if setting.get("help"):
        lines.append(f"        help    {raw(setting['help'])}")
    lines.append(f"        default {{ {default_text(setting)} }}")
    if "range" in setting:
        lo, hi = setting["range"]
        lines.append(f"        range   {{ {lo} {hi} }}")
    if kind == "menu" or (kind == "string" and "menu" in setting):
        # a string with a menu keeps its free text field: the menu only replaces the text (menureplace)
        lines.append("        menu {" if kind == "menu" else "        menureplace {")
        lines += [f"            {q(value)} {q(label)}" for value, label in setting["menu"]]
        lines.append("        }")
    if with_control:
        ctl = control_name(attr)
        lines.append(f"        disablewhen {raw('{ ' + ctl + ' == block } { ' + ctl + ' == none }')}")
    lines.append("    }")
    return lines


def folder_name(category):
    """Folder (internal) names are unique per LOP across every renderer's .ds file: Karma's own files already use
    "global", "Light", "Geometry", "Shading", "Sampling", ... and a duplicate makes Houdini warn (and sometimes hang)."""
    return "cycles_" + re.sub(r"[^A-Za-z0-9]+", "_", category).strip("_")


def render_group(renderer, defaults, group_name, group, scope, notes=None):
    """scope: Global (the Render Settings folder), Viewport (the settings flagged `viewport`) or Plain
    (other groups: Light, Geometry, Aov, Product; categories become collapsible folders)."""
    settings = [dict(s, default=defaults.get(s["attr"], s["default"])) for s in group["settings"]
                if scope != "Viewport" or s.get("viewport")]
    for s in settings:
        if notes and s["attr"] in notes:
            s["help"] = f"{s.get('help', '')} {notes[s['attr']]}".strip()
    header = [
        "/// Generated by tools/gen_settings_ds.py from src/houdini/settings.json: do not edit by hand.",
        f"/// Parameter definitions for the Cycles render delegate ({renderer}), group {group_name if scope == 'Plain' else scope}.",
        "",
        '#include "$HFS/houdini/soho/parameters/CommonMacros.ds"',
        "{",
        '    name        "cycles"',
        f"    label       {q(group['label'])}",
        '    parmtag     { spare_opfilter        "!!SHOP/PROPERTIES!!" }',
        '    parmtag     { spare_classtags       "render" }',
        "",
    ]
    body = []
    if scope in ("Global", "Plain"):
        if scope == "Global":
            body += ["    group {", '        name "cycles_global"', '        label "Global"']
        categories = []
        for s in settings:
            if s.get("category", "Settings") not in categories:
                categories.append(s.get("category", "Settings"))
        for cat in categories:
            body += ["    groupcollapsible {", f"        name {q(folder_name(cat))}", f"        label {q(cat)}",
                     '        grouptag { "group_default" "1" }']
            for s in settings:
                if s.get("category", "Settings") == cat:
                    body += parm_blocks(s, with_control=True, viewport_scope=False)
            body.append("    }")
        if scope == "Global":
            body.append("    }")
    else:
        for s in settings:
            body += parm_blocks(s, with_control=False, viewport_scope=True)
    return "\n".join(header + body + ["}", ""])


def variants(data):
    return {name: v for name, v in data["variants"].items() if isinstance(v, dict)}


def checked_defaults(data):
    """The defaults of every variant, each of them a known setting with a value it can take."""
    known = {s["attr"]: s for g in data["groups"].values() for s in g["settings"]}
    for name, v in variants(data).items():
        for attr, value in v["defaults"].items():
            setting = known.get(attr)
            assert setting, f"{name}: {attr} is not a setting"
            types = {"int": int, "float": (int, float), "toggle": bool, "menu": str, "string": str}[setting["type"]]
            assert isinstance(value, types), f"{name}: {attr} = {value!r} is not a {setting['type']}"
            if setting["type"] == "menu":
                assert value in [m[0] for m in setting["menu"]], f"{name}: {attr} = {value!r} is not in its menu"
    return known


def render_header(data):
    known = checked_defaults(data)
    lines = [
        "// Generated by tools/gen_settings_ds.py from src/houdini/settings.json: do not edit by hand.",
        "#pragma once",
        "",
        "struct HdHouCyclesVariantDefault {",
        "  const char *variant;  // the renderer plugin",
        "  const char *key;",
        "  char type;            // b(ool), i(nt), f(loat), s(tring)",
        "  double number;",
        "  const char *text;",
        "};",
        "",
        "static const HdHouCyclesVariantDefault kHdHouCyclesVariantDefaults[] = {",
    ]
    for name, v in variants(data).items():
        for attr, value in v["defaults"].items():
            kind = known[attr]["type"]
            if kind in ("menu", "string"):
                lines.append(f"    {{{q(name)}, {q(attr)}, 's', 0.0, {q(value)}}},")
            else:
                code = {"toggle": "b", "int": "i", "float": "f"}[kind]
                lines.append(f"    {{{q(name)}, {q(attr)}, '{code}', {float(value)!r}, nullptr}},")
    return "\n".join(lines + ["};", ""])


def shared_tab_notes(data):
    """Houdini skips a parameter a node already has (loputils.addDialogScriptFolder), and a parameter's name is its USD
    attribute, so the Render Settings LOP has one tab for all variants, as with Karma CPU and XPU. It can only show one
    default: its help says what the other variants start from."""
    notes = {}
    for v in variants(data).values():
        if "Global" not in v["ds"]:
            for attr, value in v["defaults"].items():
                notes[attr] = f"Not authored, {v['label']} uses {json.dumps(value)}."
    return notes


def outputs():
    data = json.loads(SRC.read_text())
    files = {}
    for renderer, v in variants(data).items():
        defaults = v["defaults"]
        for name in v["ds"]:
            if name in ("Global", "Viewport"):
                group = data["groups"]["Global"]
                if name == "Viewport" and not any(s.get("viewport") for s in group["settings"]):
                    continue
                notes = shared_tab_notes(data) if name == "Global" else None
                files[f"{renderer}_{name}.ds"] = render_group(renderer, defaults, "Global", group, name, notes)
            # Light, Geometry, Camera, Product and Aov: one file per group that has settings (Houdini shows the
            # folder on the matching LOP, see docs/houdini_integration.md)
            elif data["groups"][name]["settings"]:
                files[f"{renderer}_{name}.ds"] = render_group(renderer, defaults, name, data["groups"][name], "Plain")
    return files


def main():
    files = {OUT / n: t for n, t in outputs().items()}
    files[HEADER] = render_header(json.loads(SRC.read_text()))
    if "--check" in sys.argv[1:]:
        stale = [p for p, t in files.items() if not p.exists() or p.read_text() != t]
        # a .ds a variant no longer lists would still be installed and shown
        stale += [p for p in OUT.glob("*.ds") if p not in files]
        for p in stale:
            print("FAIL stale:", p.relative_to(ROOT))
        if not stale:
            print("OK:", ", ".join(p.name for p in files))
        sys.exit(1 if stale else 0)
    OUT.mkdir(parents=True, exist_ok=True)
    for p, t in files.items():
        p.write_text(t)
        print("wrote", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
