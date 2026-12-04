#!/usr/bin/env python3
"""Lists every MaterialX `ND_*` node and Karma `kma_*` node Houdini registers and says whether the delegate maps it.

    python3 tools/gen_mtlx_coverage.py                 # writes docs/mtlx_coverage.md
    python3 tools/gen_mtlx_coverage.py --check         # exit 1 if the page is stale
    python3 tools/gen_mtlx_coverage.py --dump /opt/hfs21.0 --dump /opt/hfs22.0   # refresh tools/data/sdr_nodes.json

The node names are the shader nodes of Houdini's Sdr registry, i.e. what a Hydra material network can
contain; `--dump` runs `hython` once per install and stores them in `tools/data/sdr_nodes.json`, so the page
itself needs no Houdini. What the delegate implements is read from `src/delegate/material.cpp`: the node
operations matched there (`op == "name"`, the unary-maths table, `is(def, {...})`), the node ids matched
whole (`"ND_..."`, `"kma_..."`) and the aliases of `canonicalId`. A definition counts as mapped when its
operation is matched and its type is not excluded below; APPROX marks operations whose result is known to
differ from MaterialX's or Karma's.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "delegate" / "material.cpp"
DATA = ROOT / "tools" / "data" / "sdr_nodes.json"
GRAPHS = ROOT / "tools" / "data" / "mtlx_graphs.json"  # definition -> definitions of the nodes of its node graph
PAGE = ROOT / "docs" / "mtlx_coverage.md"

TYPES = ("float", "color3", "color4", "vector2", "vector3", "vector4")
# Definitions that work through MaterialXGenOsl with cycles:shading_system osl, each checked by a scene (docs/osl.md). With SVM
# they are as unmapped as the rest. Others may generate and compile; only what a scene has checked is listed.
OSL_NOTE = "OSL only: MaterialXGenOsl, with cycles:shading_system osl; checked by M04_osl_mtlx or, in Houdini 22, M04_osl_mtlx_22"
OSL_NODES = {"ND_over_color4", "ND_disjointover_color4", "ND_in_color4", "ND_out_color4", "ND_mask_color4", "ND_matte_color4",
             "ND_premult_color4", "ND_unpremult_color4", "ND_heighttonormal_vector3", "ND_flake2d", "ND_flake3d",
             "ND_hextilednormalmap_vector3"}
# types of a definition that the code does not handle even though the operation is mapped
NO_TYPES = {"matrix33", "matrix44", "string", "filename", "lightshader", "displacementshader", "volumeshader",
            "surfaceshader", "BSDF", "EDF", "VDF", "multioutput", "integer", "boolean", "array", "stringarray"}
# operation -> types handled in addition to the scalar/vector/colour ones
EXTRA_TYPES = {
    "mix": {"bsdf", "edf", "vdf", "surfaceshader", "volumeshader", "displacementshader"},
    "add": {"bsdf", "edf", "vdf"},
    "dot": {"integer", "boolean", "surfaceshader", "volumeshader", "displacementshader"},
    "constant": {"integer", "boolean"},
    "ifgreater": {"integer", "boolean"}, "ifgreatereq": {"integer", "boolean"}, "ifequal": {"integer", "boolean"},
    "absval": {"integer"}, "floor": {"integer"}, "ceil": {"integer"}, "round": {"integer"},
    "add_": set(),
    # integer maths and the values the delegate folds on the host (matrices, material.cpp matrixNode)
    "subtract": {"integer"}, "geompropvalue": {"integer", "boolean"}, "ifgreater_": set(),
}
MATRIX_OPS = {"add", "subtract", "multiply", "divide", "dot", "constant", "switch", "ifequal", "ifgreater", "ifgreatereq", "transpose",
              "invertmatrix", "creatematrix", "determinant", "extract"}
for _op in MATRIX_OPS:
    EXTRA_TYPES.setdefault(_op, set()).update({"matrix33", "matrix44"})
EXTRA_TYPES["add"].add("integer")
# operations that only take some of the usual types
ONLY_TYPES = {"screen": {"float", "color3", "color4"}, "dodge": {"float", "color3", "color4"},
              "burn": {"float", "color3", "color4"}, "overlay": {"float", "color3", "color4"},
              "plus": {"float", "color3", "color4"}, "difference": {"float", "color3", "color4"}}
# operation -> note for results that are MaterialX's, where a comparison with Karma raises the question
EXACT_NOTES = {
    "place2d": "texcoord not connected is (0, 0), not the UV map: the definition has value \"0.0, 0.0\" and no defaultgeomprop, the only "
               "texcoord input of the library like that. Karma 21 and 22 do the same: constant (0.300, 0.599, 0) in Karma 22 for offset "
               "(-0.3, -0.6); black when the result is negative (M04_mtlx_texcoord)",
}
# operation -> note for results that are not MaterialX's
APPROX = {
    "curveadjust": "no generator implements the node (deprecated proposal): linear between the knots, constant outside",
    "noise2d": "Cycles noise (same range, other pattern)", "noise3d": "Cycles noise (same range, other pattern)",
    "fractal2d": "Cycles noise octaves", "fractal3d": "Cycles noise octaves",
    
    "worleynoise2d": "Cycles Voronoi F1/F2; the third feature repeats F2",
    "worleynoise3d": "Cycles Voronoi F1/F2; the third feature repeats F2",
    "oren_nayar_diffuse": "Cycles diffuse roughness", "burley_diffuse": "Cycles diffuse roughness",
    "dielectric": "R: Principled specular only (with its thin film); T: Refraction; RT: Glass (no film); tangent ignored",
    "conductor": "Cycles Metallic BSDF; anisotropy from the roughness ratio",
    "generalized_schlick": "Metallic BSDF with F82 tint; exponent and colour90 ignored",
    "layer": "dielectric over base: base attenuated by Fresnel; no albedo scaling",
    "sheen": "Cycles sheen", "subsurface": "random walk SSS; weight scales the colour only",
    "surface": "transmission and thin_walled ignored", "bump": "Cycles bump node",
    "separate4": "alpha only from an authored constant", "luminance": "alpha not carried",
    "image": "no layer, frame range or vaddressmode", "tiledimage": "realworld sizes only as a ratio",
    "triplanarprojection": "one image box-projected (filex), blend mapped to Cycles' blend",
    "tangent": "needs a UV map; index ignored. From the UV tangent, both triangles of a quad alike; matches Karma 22 within 0.006 in object space (M04_mtlx_position)", "bitangent": "needs a UV map. Normal x UV tangent, both triangles of a quad alike; matches Karma 22 within 0.001 in object space (M04_mtlx_position)",
    "switch": "which as float; up to 10 inputs", "ambientocclusion": "cone angle ignored",
    "lama": "Cycles closures; add weights up to 1; sss radius unit; iridescence not mapped",
    "hmtlxbias": "analytic definition (Karma differs by 15 %)", "hmtlxgain": "analytic definition (Karma differs by 6 %)",
    "artistic_ior": "", "blackbody": "Cycles blackbody (normalisation differs)",
    "kma_camerafalloff": "bias and gain not applied",
    "chiang_hair": "Cycles Principled Hair (Chiang) with three times the absorption (Karma 22 renders this node much dimmer); "
                   "tint_R and tint_TRT, normal and curve_direction not read",
    "chiang_hair_absorption_from": "", "deon_hair_absorption_from": "",
    "UsdUVTexture": "", "multiply_surfaceshaderF": "closure weight up to 1",
}
# whole ids whose result is known to differ (reported as approximate)
APPROX_IDS = {
    "ND_open_pbr_surface_surfaceshader": "Principled BSDF (no coat darkening)",
    "ND_standard_surface_surfaceshader": "Principled BSDF (sheen and coloured metal deviate most)",
    "ND_standard_surface_surfaceshader_100": "Principled BSDF",
    "ND_lama_layer_bsdf": "Fresnel attenuation of the base; opaque when the top has no transmission",
    "ND_lama_mix_bsdf": "analytic mix (Karma differs by 17 % at mix 0.25)",
}
# nodes the delegate never sees as shaders: Hydra resolves them into terminals or they are lights
NOT_A_SHADER = {"surfacematerial": "Hydra resolves it into the surface / displacement terminals",
                "volumematerial": "Hydra resolves it into the volume terminal",
                "light": "lights come from UsdLux", "point_light": "lights come from UsdLux",
                "directional_light": "lights come from UsdLux", "spot_light": "lights come from UsdLux",
                "point": "a light shader definition: lights come from UsdLux", "directional": "a light shader definition: lights come from UsdLux",
                "spot": "a light shader definition: lights come from UsdLux"}

# definitions left unmapped: why
UNMAPPED_REASONS = {
    "arrayappend": "an array of strings has no reader",
    "constant": "a string or a filename is not a value a Cycles socket holds; the nodes that take them read the authored value",
    "dot": "same: strings, filenames and light shaders are not socket values",
    "geompropvalueuniform": "a string or a filename is not a value a Cycles socket holds",
    "frame": "a material network carries no frame: Hydra evaluates the shader at one time and Cycles has no time input",
    "time": "same as frame",
    "conical": "an EDF with a cone: not built (only the uniform EDF is)",
    "measured": "an EDF from an IES file: not built",
    "generalized_schlick": "an EDF: not built",
    "hextiledimage": "Houdini 22 only (the definition is not in Houdini 21's registry): pending in Houdini 22",
    "osl_set": "Houdini 22 only (an OSL helper): pending in Houdini 22",
    "thin_film": "deprecated in MaterialX 1.39 (the thinfilm_* inputs of dielectric_bsdf replace it, and those are mapped): a standalone film "
                 "over a BSDF built elsewhere cannot be added, Cycles has the film on the Principled BSDF only",
}

KARMA_NOTES = {
    "kma_volume": ("yes", "absorption, scattering, emission, anisotropy, `secondarymix` / `secondaryanisotropy` (second phase lobe), `contributionmodifier` (c per scattering from the start level, above 1 too), `extinctionmodifier` (exp(-m k)), constants or linked inputs"),
    "kma_ramp_float": ("yes", "linear and constant bases; other bases are linear"),
    "kma_ramp_color": ("yes", "linear and constant bases; other bases are linear"),
    "kma_rampconst_float": ("yes", "constant steps"), "kma_rampconst_color": ("yes", "constant steps"),
    "kma_voronoinoise2d_float": ("approx", "Cycles Voronoi; cell positions p1..p3 are of F1 / F2 only"),
    "kma_voronoinoise3d_float": ("approx", "Cycles Voronoi; cell positions p1..p3 are of F1 / F2 only"),
    "kma_rayswitch_color": ("yes", "camera, diffuse, glossy, transmission, volume and shadow rays; `raytype` output empty"),
    "kma_rayswitch_float": ("yes", "same as the colour node"),
    "kma_ao": ("approx", "Cycles ambient occlusion (cone angle, trace set and frontface ignored)"),
    "kma_roundededge": ("approx", "Cycles bevel; `roundMask` is 0"),
    "ND_kma_camerafalloff": ("approx", "facing ratio; bias and gain not applied"),
    "kma_physicallens": ("yes", "camera lens (M6, not a shader)"),
    "kma_hair": ("approx", "Cycles Principled Hair (Chiang) within 10 % of Karma 22; roughness_advanced, roughness_ttscale and "
                           "roughness_trtscale are not read (Cycles fixes them), hairID needs customHairID"),
    "kma_fur": ("approx", "as kma_hair plus the medulla, built from closures fitted to Karma 22 (M09_fur_medulla, within 18 %); "
                          "cortex normals, the extra R lobe and wetness are not mapped"),
    "kma_fur_2": ("approx", "as kma_fur"),
    "kma_melanin": ("approx", "absorption linear in the melanin (12.5 times Cycles' pigment), for kma_hair's `absorption`; mode 1 "
                              "reads the eumelanin only; `color` is exp(-absorp)"),
}
KARMA_REASONS = {
    "kma_curvature": "Cycles' pointiness is a per-vertex estimate that depends on the tessellation, not a curvature in scene units: not mapped",
    "kma_distance": "no distance-to-geometry query in Cycles' nodes",
    "kma_pyropreview": "pyro shader graph (M5 gap)",
    "kma_whitewater": "no equivalent",
    "kma_lfilter_attenuation": "light filters (M3 gap)", "kma_lfilter_barndoor": "light filters (M3 gap)",
    "kma_lfilter_blocker": "light filters (M3 gap)", "kma_lfilter_gel": "light filters (M3 gap)",
    "kma_lfilter_gobo": "light filters (M3 gap)", "kma_light_projection": "light filters (M3 gap)",
    "kma_pcread": "point cloud reads: no equivalent", "kma_roommap": "no equivalent",
    "kma_room_multimap": "no equivalent",
    "kma_ocio_transform": "colour transforms are done by husk", "kma_pathswitch": "string switch: no equivalent",
    "kma_hextiled_triplanar_normal": "the colour version is built; the normal one (same graph on normals) is not",
}
for _name in ("kma_deriv_2d_float", "kma_deriv_2d_vector", "kma_deriv_2d_vector2", "kma_stderiv_float",
              "kma_stderiv_vector", "kma_stderiv_vector2"):
    KARMA_REASONS[_name] = "screen-space derivatives: no equivalent"
for _name in ("kma_rayimport_mat2", "kma_rayimport_mat3", "kma_rayimport_mat4"):
    KARMA_REASONS[_name] = "a matrix is not a socket in Cycles, and no ray property of that type exists to read"
for _name in ("kma_rayimport_bool", "kma_rayimport_float", "kma_rayimport_int"):
    KARMA_NOTES[_name] = ("approx", "`ray:level` (Cycles' Ray Depth) and `ray:isshadowray` (Is Shadow Ray), the two names Houdini's "
                                    "materials import; any other name gives the node's `in` (the ray exports other shaders write are not carried)")
for _name in ("kma_rayimport_vec2", "kma_rayimport_vec3", "kma_rayimport_vec4"):
    KARMA_NOTES[_name] = ("approx", "no vector ray property is read: gives `in`")
KARMA_NOTES["kma_color_hextiling"] = ("yes", "Mikkelsen's hex tiling as Karma runs it (same cell-noise random numbers, core patch 0024): equal to a Python "
                                      "recomputation within 0.004 (M04_karma_hextiling), Karma 21 within its render noise (0.03); `weights` is the blended "
                                      "weights of the three tiles (Karma's swizzled copy for colouring is not built), `direction`/tangent alignment not read")
KARMA_NOTES["kma_normalmap_hextiling"] = ("yes", "tangent-space normal maps, `height`, `invert`: equal to a Python recomputation within 0.001 on a flat quad "
                                          "(M04_karma_hextiling_normal); the object-space mode and a curved surface are not tested")
KARMA_NOTES["kma_hextiled_triplanar_color"] = ("approx", "three hex-tiled planes blended by the object normal (the graph of Houdini's kmaNodeGraphs, rebuilt); "
                                               "a flat quad matches 0.01, tilted ones 0.04 - 0.07 as Karma does (M04_karma_hextiling_triplanar)")
KARMA_NOTES["kma_tangentrotate"] = ("yes", "`amount` in turns, clockwise about the axis, on the surface's tangent and normal (Karma 21 values, "
                                    "M04_karma_nodes_final); Karma ignores an authored tangent / axis, Cycles uses them")
KARMA_REASONS["kma_hextiled_triplanar_normal"] = "the colour version is built; the normal one (same graph on normals) is not"
for _name in ("kma_voronoinoise2d_vector2", "kma_voronoinoise2d_vector3", "kma_voronoinoise3d_vector2",
              "kma_voronoinoise3d_vector3"):
    KARMA_NOTES[_name] = ("approx", "Cycles Voronoi F1 / F2 (the third feature repeats F2)")


def parse_source():
    text = SOURCE.read_text()
    ops = set(re.findall(r'\bop == "([a-z0-9_]+)"', text))
    ops |= set(re.findall(r'\{"([a-z0-9_]+)", ccl::NODE_MATH_', text))
    for group in re.findall(r"is\(def, \{([^}]*)\}\)", text):
        ops |= set(re.findall(r'"([a-z0-9_]+)"', group))
    ids = set(re.findall(r'"((?:ND_|kma_)[A-Za-z0-9_]+)"', text))
    prefixes = set(re.findall(r'op\.rfind\("([a-z0-9_]+)", 0\) == 0', text))
    for kind in re.findall(r'kind == "([a-z_]+)"', text):  # ND_lama_<kind>
        ids.add("ND_lama_" + kind)
    ids.discard("ND_lama_")
    return ops, ids, prefixes


def split_id(name):
    """Like parseNodeDef in material.cpp: ND_multiply_color3FA -> ('multiply', 'color3')."""
    rest = name[3:]
    cut = rest.rfind("_")
    if cut < 0:
        return rest, ""
    op, typ = rest[:cut], rest[cut + 1:]
    if typ.endswith("FA") and len(typ) > 2:
        typ = typ[:-2]
    for known in ("_float", "_color3", "_color4", "_vector2", "_vector3", "_vector4"):
        if op.endswith(known) and not op.startswith("convert_"):
            op = op[:-len(known)]
            break
    return op, typ


# inner nodes of node graphs that are handled without a definition of their own: the outputs of separateN and the matrix
# constants (a matrix is passed on as a value, see expandNodeGraph)
GRAPH_INNER_OK = {"ND_separate2_multioutput", "ND_separate3_multioutput", "ND_separate4_multioutput",
                  "ND_constant_matrix33", "ND_constant_matrix44"}


def ARRAY_STATUS(name):
    """arrayappend: the delegate concatenates the arrays on the host (arrayValue). Only vector2 arrays have a reader, curveadjust."""
    if name.endswith("vector2array") and "vector2array" in name.replace("ND_arrayappend_", ""):
        return "yes", "folded on the host, read by curveadjust (M04_mtlx_curveadjust)"
    if "string" in name:
        return "no", "no node reads an array of strings"
    return "approx", "folded on the host; no definition reads an array of this type, so it never shows in a render"


def status(name, ops, ids, prefixes):
    """('yes' | 'approx' | 'no', note) for one definition."""
    if name.startswith("ND_atan2_") and name.endswith("_1_38"):  # Houdini's 1.38 compatibility definitions
        return "yes", ""
    if name in ("ND_normalmap_1_38", "ND_normalmap_vector2_1_38"):
        return "yes", "alias of ND_normalmap"
    if name in ids:
        op, _ = split_id(name) if name.startswith("ND_") else (name, "")
        note = APPROX_IDS.get(name) or APPROX.get(op, "") or APPROX.get(name[3:], "")
        return ("approx" if note else "yes"), note
    if name.startswith("ND_Usd"):  # canonicalId
        return "yes", "same node as the USD one"
    if not name.startswith("ND_"):
        return "no", ""
    op, typ = split_id(name)
    base = typ[:-1] if typ.endswith("I") and typ[:-1] in TYPES else typ
    if typ.startswith("matrix") and typ[-1] in "IB":  # ND_switch_matrix33I, ND_ifequal_matrix44B: the selector's type
        base = typ[:-1]
    if "arrayappend" in name:
        return ARRAY_STATUS(name)
    if op in NOT_A_SHADER:
        return "yes", NOT_A_SHADER[op]
    if not (op in ops or any(op.startswith(p) for p in prefixes)):
        return "no", ""
    allowed = ONLY_TYPES.get(op)
    if allowed and base not in allowed:
        return "no", ""
    if base in NO_TYPES and base not in EXTRA_TYPES.get(op, set()):
        return "no", ""
    if op in ("separate2", "separate3", "separate4", "combine2", "combine3", "combine4") and base not in TYPES[1:]:
        return "no", ""
    if "array" in name:
        return "no", ""
    note = APPROX.get(op, "")
    return ("approx" if note else "yes"), note


def dump_graphs(hfs_list):
    """ND id of every definition implemented as a node graph -> ND ids of the nodes inside (read from the MaterialX libraries
    of the Houdini installs; the definition of an inner node is the one of its category and type whose inputs match)."""
    import xml.etree.ElementTree as ET
    graphs = {}
    for hfs in hfs_list:
        defs, found = [], []
        for f in sorted(Path(hfs, "houdini", "materialx", "libraries").rglob("*.mtlx")):
            try:
                root = ET.parse(f).getroot()
            except ET.ParseError:
                continue
            for d in root.iter("nodedef"):
                outs = [o.get("type") for o in d.findall("output")]
                defs.append((d.get("name"), d.get("node"), outs[0] if outs else "multioutput",
                             {i.get("name"): i.get("type") for i in d.findall("input")}))
            found += [(g, f) for g in root.iter("nodegraph") if g.get("nodedef")]
        for g, _ in found:
            inner = []
            for node in g:
                if node.tag in ("input", "output"):
                    continue
                typ = node.get("type")
                given = {i.get("name"): i.get("type") for i in node.findall("input")}
                best, score = None, -1
                for name, cat, out, ins in defs:
                    if cat != node.tag or out != typ:
                        continue
                    if any(k not in ins or ins[k] != t for k, t in given.items() if t != "string" or k in ins):
                        continue
                    if score < 0 or len(given) > score:
                        best, score = name, len(given)
                inner.append(best or f"ND_{node.tag}_{typ}")
            graphs[g.get("nodedef")] = sorted(set(inner))
    GRAPHS.write_text(json.dumps(graphs, indent=0, sort_keys=True) + "\n")


GRAPH_NOTE = "expanded from the node graph of Houdini's MaterialX library"


def graph_status(name, graphs, ops, ids, prefixes, depth=0):
    """True when `name` is a node graph whose inner nodes are all mapped (or graphs themselves)."""
    inner = graphs.get(name)
    if inner is None or depth > 6:
        return False
    for node in inner:
        if node == name:
            return False
        if node in GRAPH_INNER_OK or status(node, ops, ids, prefixes)[0] != "no":
            continue
        if not graph_status(node, graphs, ops, ids, prefixes, depth + 1):
            return False
    return True


def dump(hfs_list):
    dump_graphs(hfs_list)
    data = json.loads(DATA.read_text()) if DATA.exists() else {}
    code = ("from pxr import Sdr\nimport json\n"
            "print('NODES', json.dumps(sorted(n for n in Sdr.Registry().GetShaderNodeNames() "
            "if n.startswith('ND_') or n.startswith('kma_'))))")
    for hfs in hfs_list:
        out = subprocess.run(["bash", "-c", f"cd {hfs} && source ./houdini_setup >/dev/null && hython -c \"{code}\""],
                             capture_output=True, text=True, check=True).stdout
        line = [l for l in out.splitlines() if l.startswith("NODES ")][-1]
        data[Path(hfs).name.replace("hfs", "").replace(".0", "")] = json.loads(line[6:])
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(data, indent=0) + "\n")


def render():
    data = json.loads(DATA.read_text())
    versions = sorted(data)
    names = sorted(set().union(*[set(v) for v in data.values()]))
    ops, ids, prefixes = parse_source()
    graphs = json.loads(GRAPHS.read_text()) if GRAPHS.exists() else {}
    nd = [n for n in names if n.startswith("ND_")]
    kma = [n for n in names if n.startswith("kma_")]
    rows = defaultdict(list)
    for name in nd:
        op, typ = split_id(name)
        if name.startswith("ND_lama_"):
            op, typ = "lama", name[8:]
        s, note = status(name, ops, ids, prefixes)
        if s == "no" and graph_status(name, graphs, ops, ids, prefixes):
            s, note = "graph", GRAPH_NOTE
        if s == "no" and name in OSL_NODES:
            s, note = "osl", OSL_NOTE
            if name == "ND_heighttonormal_vector3":
                note += "; Houdini 22 only: Houdini 21's definition stays untranslated (docs/osl.md)"
        rows[op].append((name, typ, s, note or (EXACT_NOTES.get(op, "") if s == "yes" else "")))
    total = len(nd)
    done = sum(1 for r in rows.values() for x in r if x[2] != "no")
    approx = sum(1 for r in rows.values() for x in r if x[2] == "approx")
    cats = len(rows)
    cats_done = sum(1 for r in rows.values() if any(x[2] != "no" for x in r))
    kma_status = {n: KARMA_NOTES.get(n, status(n, ops, ids, prefixes)) for n in kma}
    kdone = sum(1 for v in kma_status.values() if v[0] != "no")
    out = ["# MaterialX and Karma node coverage", "",
           "Generated by `tools/gen_mtlx_coverage.py`; do not edit by hand (`--check` fails when it is stale). The "
           "node names are the shader nodes of Houdini's Sdr registry for Houdini "
           + " and ".join(versions) + " (what a Hydra material network can contain: the MaterialX library, "
           "Houdini's own `ND_hmtlx*`, `ND_lama_*`, `ND_Usd*` and the Karma `kma_*` nodes), stored in "
           "`tools/data/sdr_nodes.json`; what is mapped is read from `src/delegate/material.cpp`.", "",
           f"**MaterialX / Houdini `ND_*`: {done} of {total} node definitions mapped** ({approx} of them approximate), "
           f"**{cats_done} of {cats} operations** (a name counts once, with all its types; mapped when at least one type is).",
           f"**Karma `kma_*`: {kdone} of {len(kma)} nodes mapped.**", "",
           "Status: **yes** = mapped to Cycles nodes and exercised by a scene (`M04_mtlx_*`, `M04_karma_nodes`, "
           "see [features.md](features.md)); **graph** = a definition that is a node graph in Houdini's MaterialX libraries: "
           "the delegate expands it into mapped nodes (`mtlxGraph.cpp`), the patterns and colour transforms are exercised by "
           "`M04_mtlx_graphs`; **osl** = only with `cycles:shading_system` osl, through MaterialXGenOsl ([osl.md](osl.md)); "
           "**approx** = mapped, result differs from the definition (note); **no** = not "
           "mapped: the delegate reports it once with `TF_WARN` and uses the default value of the input (a surface that "
           "cannot be built becomes the default diffuse).", "",
           "## Karma nodes (`kma_*`)", "", "| Node | Status | Note |", "|---|---|---|"]
    for n in kma:
        s, note = kma_status[n]
        if s == "no":
            note = KARMA_REASONS.get(n, "not mapped")
        out.append(f"| `{n}` | {s} | {note} |")
    out += ["", "## MaterialX and Houdini `ND_*` operations", "",
            "| Operation | Mapped / definitions | Status | Types mapped | Note |", "|---|---|---|---|---|"]
    for op in sorted(rows):
        r = rows[op]
        n_done = sum(1 for x in r if x[2] != "no")
        if n_done == 0:
            state = "no"
        elif n_done < len(r):
            state = "partial"
        elif any(x[2] == "approx" for x in r):
            state = "approx"
        elif all(x[2] == "graph" for x in r):
            state = "graph"
        elif all(x[2] == "osl" for x in r):
            state = "osl"
        else:
            state = "yes"
        types = ", ".join(sorted({x[1] for x in r if x[2] != "no"})) if n_done else ""
        if len(types) > 60:
            types = types[:57] + "..."
        notes = sorted({x[3] for x in r if x[3]})
        out.append(f"| `{op}` | {n_done} / {len(r)} | {state} | {types} | {'; '.join(notes)} |")
    out += ["", "## Definitions not mapped", ""]
    missing = defaultdict(list)
    for op, r in rows.items():
        for name, typ, s, _ in r:
            if s == "no":
                missing[op].append(name)
    for op in sorted(missing):
        names_ = missing[op]
        shown = ", ".join(f"`{n}`" for n in names_[:6]) + (f" and {len(names_) - 6} more" if len(names_) > 6 else "")
        reason = UNMAPPED_REASONS.get(op) or UNMAPPED_REASONS.get(op.split("_")[0])
        out.append(f"- `{op}`: {shown}" + (f" ({reason})" if reason else ""))
    return "\n".join(out) + "\n", (done, total, approx, cats_done, cats, kdone, len(kma))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump", action="append", help="refresh tools/data/sdr_nodes.json from this Houdini install")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.dump:
        dump(args.dump)
    text, numbers = render()
    if args.check:
        if not PAGE.exists() or PAGE.read_text() != text:
            print("docs/mtlx_coverage.md is stale: run tools/gen_mtlx_coverage.py", file=sys.stderr)
            return 1
        return 0
    PAGE.write_text(text)
    print("ND mapped %d/%d (approx %d); operations %d/%d; kma %d/%d" % numbers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
