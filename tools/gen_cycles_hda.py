#!/usr/bin/env hython
"""Generates the Cycles shader VOP types (an HDA library) from the Cycles node registry dump.

    hython tools/gen_cycles_hda.py <cycles_nodes.json> <out.hda> [node ...] [--table docs/cycles_native_nodes.md]

Input: src/houdini/cycles_nodes.json, written by tools/dump_cycles_nodes.cpp (every ccl::NodeType of type SHADER with
its sockets, defaults and enum values). Output: one HDA file with one VOP type per node, built with Houdini's own
`shaderhda` module (the one `mtlx2hda.py` uses for the MaterialX and Karma nodes), so the nodes are ordinary
shader VOPs: render mask `cycles`, shader name (the USD `info:id`) `cycles:<node>`, Tab menu "Cycles/<group>".
With --table also writes the coverage table docs/cycles_native_nodes.md.

Socket rules (the delegate, src/delegate/cyclesNodes.cpp, reads the same names):
  * a LINKABLE socket is a VOP input with a parameter; a socket with a default link (Normal, Tangent, Vector of the
    textures ...) has the connector only, because its value is replaced by a link when nothing is connected
  * other sockets (enums, booleans, strings) are parameters without connector; enums are strings holding the
    Cycles enum names, so USD stays readable and the delegate maps them with the node's own NodeEnum
  * SVM_INTERNAL sockets, the `tex_mapping.*` struct members and transforms are not exposed
  * closures are VOP type `surface` (volume closures `volume`, displacement `displacement`); the nodes that work in
    both worlds have two signatures (Surface / Volume) and the signature picks the terminal
  * array sockets (`ramp`, `curves`) are Houdini ramp parameters (authored as <name>_keys / _values / _basis)
"""
import json
import sys

import hou
import shaderhda

# Cycles node name -> (Tab menu group, label). Everything not listed is not exposed: the convert_* nodes (automatic
# type conversion), legacy duplicates (mix, combine_rgb ...), internals (output, mix_closure_weight, aov_output: the
# delegate adds its own AOV outputs), background_shader (world shader) and convert_closure_to_color (Shader to RGB is
# EEVEE only: Cycles gives garbage, measured).
CATALOG = {
    # shaders
    "principled_bsdf": ("Shader", "Principled BSDF"),
    "diffuse_bsdf": ("Shader", "Diffuse BSDF"),
    "glossy_bsdf": ("Shader", "Glossy BSDF"),
    "metallic_bsdf": ("Shader", "Metallic BSDF"),
    "glass_bsdf": ("Shader", "Glass BSDF"),
    "refraction_bsdf": ("Shader", "Refraction BSDF"),
    "translucent_bsdf": ("Shader", "Translucent BSDF"),
    "transparent_bsdf": ("Shader", "Transparent BSDF"),
    "sheen_bsdf": ("Shader", "Sheen BSDF"),
    "phong_bsdf": ("Shader", "Phong BSDF"),
    "toon_bsdf": ("Shader", "Toon BSDF"),
    "hair_bsdf": ("Shader", "Hair BSDF"),
    "principled_hair_bsdf": ("Shader", "Principled Hair BSDF"),
    "ray_portal_bsdf": ("Shader", "Ray Portal BSDF"),
    "subsurface_scattering": ("Shader", "Subsurface Scattering"),
    "emission": ("Shader", "Emission"),
    "holdout": ("Shader", "Holdout"),
    "mix_closure": ("Shader", "Mix Shader"),
    "add_closure": ("Shader", "Add Shader"),
    "absorption_volume": ("Shader", "Volume Absorption"),
    "scatter_volume": ("Shader", "Volume Scatter"),
    "principled_volume": ("Shader", "Principled Volume"),
    # textures
    "image_texture": ("Texture", "Image Texture"),
    "environment_texture": ("Texture", "Environment Texture"),
    "sky_texture": ("Texture", "Sky Texture"),
    "noise_texture": ("Texture", "Noise Texture"),
    "voronoi_texture": ("Texture", "Voronoi Texture"),
    "wave_texture": ("Texture", "Wave Texture"),
    "magic_texture": ("Texture", "Magic Texture"),
    "gradient_texture": ("Texture", "Gradient Texture"),
    "checker_texture": ("Texture", "Checker Texture"),
    "brick_texture": ("Texture", "Brick Texture"),
    "gabor_texture": ("Texture", "Gabor Texture"),
    "white_noise_texture": ("Texture", "White Noise Texture"),
    "ies_light": ("Texture", "IES Texture"),
    "point_density_texture": ("Texture", "Point Density"),
    # colour
    "mix_color": ("Color", "Mix Color"),
    "invert": ("Color", "Invert Color"),
    "hsv": ("Color", "Hue/Saturation/Value"),
    "gamma": ("Color", "Gamma"),
    "brightness_contrast": ("Color", "Brightness/Contrast"),
    "rgb_curves": ("Color", "RGB Curves"),
    "light_falloff": ("Color", "Light Falloff"),
    # vector
    "mapping": ("Vector", "Mapping"),
    "normal": ("Vector", "Normal"),
    "normal_map": ("Vector", "Normal Map"),
    "bump": ("Vector", "Bump"),
    "displacement": ("Vector", "Displacement"),
    "vector_displacement": ("Vector", "Vector Displacement"),
    "vector_curves": ("Vector", "Vector Curves"),
    "vector_rotate": ("Vector", "Vector Rotate"),
    "vector_transform": ("Vector", "Vector Transform"),
    "set_normal": ("Vector", "Set Normal"),
    # converters
    "math": ("Converter", "Math"),
    "vector_math": ("Converter", "Vector Math"),
    "clamp": ("Converter", "Clamp"),
    "map_range": ("Converter", "Map Range"),
    "vector_map_range": ("Converter", "Vector Map Range"),
    "mix_float": ("Converter", "Mix Float"),
    "mix_vector": ("Converter", "Mix Vector"),
    "rgb_ramp": ("Converter", "Color Ramp"),
    "float_curve": ("Converter", "Float Curve"),
    "blackbody": ("Converter", "Blackbody"),
    "wavelength": ("Converter", "Wavelength"),
    "combine_color": ("Converter", "Combine Color"),
    "separate_color": ("Converter", "Separate Color"),
    "combine_xyz": ("Converter", "Combine XYZ"),
    "separate_xyz": ("Converter", "Separate XYZ"),
    "rgb_to_bw": ("Converter", "RGB to BW"),
    "color": ("Input", "RGB"),
    "value": ("Input", "Value"),
    # inputs
    "ambient_occlusion": ("Input", "Ambient Occlusion"),
    "attribute": ("Input", "Attribute"),
    "bevel": ("Input", "Bevel"),
    "camera_info": ("Input", "Camera Data"),
    "fresnel": ("Input", "Fresnel"),
    "geometry": ("Input", "Geometry"),
    "hair_info": ("Input", "Curves Info"),
    "layer_weight": ("Input", "Layer Weight"),
    "light_path": ("Input", "Light Path"),
    "object_info": ("Input", "Object Info"),
    "particle_info": ("Input", "Particle Info"),
    "point_info": ("Input", "Point Info"),
    "tangent": ("Input", "Tangent"),
    "texture_coordinate": ("Input", "Texture Coordinate"),
    "uvmap": ("Input", "UV Map"),
    "vertex_color": ("Input", "Color Attribute"),
    "volume_info": ("Input", "Volume Info"),
    "wireframe": ("Input", "Wireframe"),
}

# Sockets never exposed (inline data the file nodes take through their file name)
SKIP_SOCKETS = {("ies_light", "ies"), ("point_density_texture", "tfm"), ("image_texture", "animated"), ("environment_texture", "animated")}

# Array sockets that become Houdini ramps: node -> [(socket, [(parm name, label, kind)])]; the ramps' x runs 0..1 over
# the node's min_x..max_x
RAMPS = {
    "rgb_ramp": [("ramp", [("ramp", "Ramp", "color")])],
    "rgb_curves": [("curves", [("curve_c", "Combined", "float"), ("curve_r", "Red", "float"), ("curve_g", "Green", "float"),
                               ("curve_b", "Blue", "float")])],
    "vector_curves": [("curves", [("curve_x", "X", "float"), ("curve_y", "Y", "float"), ("curve_z", "Z", "float")])],
    "float_curve": [("curve", [("curve", "Curve", "float")])],
}
RAMP_ALPHA = {("rgb_ramp", "ramp_alpha")}  # not exposed: alpha of the Houdini colour ramp is always 1

# Nodes that exist as surface and as volume closures (signatures); the others have a fixed closure type
BOTH = {"mix_closure", "add_closure", "emission"}
VOLUME_ONLY = {"absorption_volume", "scatter_volume", "principled_volume"}
DISPLACEMENT_OUT = {"displacement", "vector_displacement"}

# Parameter folders: node -> [(socket name prefix, folder)] (first match wins)
FOLDERS = {
    "principled_bsdf": [("base_color", "Base"), ("metallic", "Base"), ("roughness", "Base"), ("ior", "Base"), ("alpha", "Base"),
                        ("normal", "Base"), ("diffuse_", "Base"), ("distribution", "Base"), ("subsurface", "Subsurface"),
                        ("specular", "Specular"), ("anisotropic", "Specular"), ("tangent", "Specular"),
                        ("transmission", "Transmission"), ("sheen", "Sheen"), ("coat", "Coat"), ("emission", "Emission"),
                        ("thin_film", "Thin Film")],
    "principled_volume": [("density", "Density"), ("color", "Color"), ("anisotropy", "Color"), ("absorption", "Color"),
                          ("emission", "Emission"), ("blackbody", "Blackbody"), ("temperature", "Blackbody")],
    "sky_texture": [("sun", "Sun"), ("air", "Atmosphere"), ("dust", "Atmosphere"), ("ozone", "Atmosphere"),
                    ("altitude", "Atmosphere"), ("turbidity", "Atmosphere"), ("ground", "Atmosphere")],
}

# Parameter tags for the USD preview surface the Material Library authors next to the Cycles terminal (Karma, Storm
# and Houdini GL show that one): same tags as mtlx2hda.py uses for standard_surface
PREVIEW = {
    "principled_bsdf": {"base_color": "ogl_diff", "metallic": "ogl_metallic", "roughness": "ogl_rough", "ior": "ogl_ior",
                        "alpha": "ogl_alpha", "coat_weight": "ogl_coat_intensity", "coat_roughness": "ogl_coat_rough",
                        "emission_color": "ogl_emit", "emission_strength": "ogl_emit_intensity",
                        "transmission_weight": "ogl_transparency"},
    "diffuse_bsdf": {"color": "ogl_diff", "roughness": "ogl_rough"},
    "emission": {"color": "ogl_emit", "strength": "ogl_emit_intensity"},
}

VOP_TYPE = {"float": "float", "int": "int", "uint": "int", "boolean": "int", "color": "color", "vector": "vector",
            "point": "vector", "normal": "vector", "point2": "vector2", "string": "string"}
FILE_SOCKETS = {("image_texture", "filename"): hou.fileType.Image, ("environment_texture", "filename"): hou.fileType.Image,
                ("ies_light", "filename"): hou.fileType.Any, ("point_density_texture", "filename"): hou.fileType.Geometry}
COLORSPACE_MENU = ["auto", "raw", "sRGB"]

LINK_MASK = (1 << 4) | (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 11) | (1 << 12)
LINKABLE, INTERNAL = 1, 4  # SVM_INTERNAL only: OSL_INTERNAL sockets (Fresnel and Layer Weight Normal) work in SVM


def title(name):
    return " ".join(w[:1].upper() + w[1:] for w in name.split("_"))


def enum_label(name):
    return name if name[:1].isdigit() or any(c.isupper() for c in name) else title(name)


def parm_template(node, sock):
    """Houdini parameter template for one input socket (None for closures)."""
    t, n, label, default = sock["type"], sock["name"], sock["ui_name"], sock.get("default")
    if t == "closure":
        return None
    if "enum" in sock:
        names = [k for k, _ in sorted(sock["enum"].items(), key=lambda kv: kv[1])]
        value = next(k for k, v in sock["enum"].items() if v == default)
        return hou.StringParmTemplate(n, label, 1, default_value=(value,), menu_items=names,
                                      menu_labels=[enum_label(k) for k in names])
    if t == "boolean":
        return hou.ToggleParmTemplate(n, label, default_value=bool(default))
    if t in ("int", "uint"):
        return hou.IntParmTemplate(n, label, 1, default_value=(int(default),))
    if t == "float":
        return hou.FloatParmTemplate(n, label, 1, default_value=(float(default),))
    if t == "color":
        return hou.FloatParmTemplate(n, label, 3, default_value=tuple(default), look=hou.parmLook.ColorSquare,
                                     naming_scheme=hou.parmNamingScheme.RGBA)
    if t in ("vector", "point", "normal"):
        return hou.FloatParmTemplate(n, label, 3, default_value=tuple(default))
    if t == "point2":
        return hou.FloatParmTemplate(n, label, 2, default_value=tuple(default))
    if t == "string":
        if (node, n) in FILE_SOCKETS:
            return hou.StringParmTemplate(n, label, 1, string_type=hou.stringParmType.FileReference,
                                          file_type=FILE_SOCKETS[(node, n)])
        if n == "colorspace":
            return hou.StringParmTemplate(n, label, 1, default_value=("auto",), menu_items=COLORSPACE_MENU,
                                          menu_labels=COLORSPACE_MENU, menu_type=hou.menuType.StringReplace)
        return hou.StringParmTemplate(n, label, 1, default_value=(default or "",))
    return None


def ramp_template(name, label, kind):
    if kind == "color":
        return hou.RampParmTemplate(name, label, hou.rampParmType.Color)
    return hou.RampParmTemplate(name, label, hou.rampParmType.Float)


def folder_of(node, sock_name):
    for prefix, folder in FOLDERS.get(node, ()):
        if sock_name.startswith(prefix):
            return folder
    return None


def tag(pt, key, value="1"):
    tags = pt.tags()
    tags[key] = value
    pt.setTags(tags)


def signature(node, closure_type, name, label):
    """One signature of a node; closure_type: VOP type of the closure sockets."""
    extra = shaderhda.ShaderParameterExtraInfos
    inputs, outputs = [], []
    n = node["name"]
    ramps = RAMPS.get(n, [])
    ramp_sockets = {s for s, _ in ramps}
    for sock in node["inputs"]:
        flags, sn = sock["flags"], sock["name"]
        if flags & INTERNAL or "." in sn or sock["type"] in ("transform", "node") or (n, sn) in SKIP_SOCKETS or (n, sn) in RAMP_ALPHA:
            continue
        if sock["type"].startswith("array_"):
            if sn in ramp_sockets:
                for parm, plabel, kind in dict(ramps)[sn]:
                    inputs.append(shaderhda.ShaderParameter(parm, "color" if kind == "color" else "float", ramp_template(parm, plabel, kind),
                                                            None, False, extra()))
            continue
        vop = closure_type if sock["type"] == "closure" else ("string" if "enum" in sock else VOP_TYPE.get(sock["type"]))
        if vop is None:
            continue
        connectable = bool(flags & LINKABLE) and sock["type"] not in ("boolean", "string") and "enum" not in sock
        pt = parm_template(n, sock)
        if pt is not None and flags & LINK_MASK:  # the connector replaces the value: no parameter to edit
            pt.hide(True)
        if pt is not None and sn in PREVIEW.get(n, {}):
            tag(pt, PREVIEW[n][sn])
        inputs.append(shaderhda.ShaderParameter(sn, vop, pt, folder_of(n, sn), connectable, extra()))
    for sock in node["outputs"]:
        if sock["type"] == "closure":
            vop = closure_type
        elif n in DISPLACEMENT_OUT:
            vop = "displacement"
        else:
            vop = VOP_TYPE[sock["type"]]
        outputs.append(shaderhda.ShaderParameter(sock["name"], vop, None, None, True, extra()))
    return shaderhda.ShaderSignature(name, label, None, inputs, outputs)


def build(node, group, label):
    n = node["name"]
    shader = shaderhda.Shader("cycles_" + n)
    shader.setShaderName("cycles:" + n)
    shader.setHdaLabel("Cycles " + label)
    shader.setRenderMask("cycles")
    shader.setVopnetMask("cycles")
    shader.setShaderType("generic")
    shader.setTabSubMenus(["Cycles/" + group])
    shader.setToolKeywords(["cycles"])
    sigs = [signature(node, "volume" if n in VOLUME_ONLY else "surface", "default", "Surface" if n in BOTH else "Default")]
    if n in BOTH:
        sigs.append(signature(node, "volume", "volume", "Volume"))
    for sig in sigs:
        ok, err = shader.signatureSet().addSignature(sig)
        assert ok, err
    shader.signatureSet().setBestDefaultSignature()
    return shader


def table(nodes, built, path):
    """docs/cycles_native_nodes.md: every registry node with its status."""
    lines = ["# Cycles native shader nodes (generated)", "",
             "Generated by `tools/gen_cycles_hda.py` from `src/houdini/cycles_nodes.json` (the Cycles 4.4.0 node registry, "
             "`tools/gen_cycles_nodes.sh`). Do not edit by hand. Design and rules: [M4b](milestones/M4b_cycles_native_shaders.md).", "",
             f"{len(built)} of {len(nodes)} registry nodes are exposed as Houdini shader VOPs (`cycles_<node>`, USD `info:id` "
             "`cycles:<node>`). Inputs and outputs keep the Cycles socket names.", "",
             "| Cycles node | Houdini label | Tab menu | Inputs | Outputs | Signatures |", "|---|---|---|---|---|---|"]
    for n in nodes:
        name = n["name"]
        if name in built:
            group, label = CATALOG[name]
            ins = [s["name"] for s in n["inputs"] if not (s["flags"] & INTERNAL) and "." not in s["name"]
                   and s["type"] not in ("transform", "node") and (name, s["name"]) not in SKIP_SOCKETS
                   and (name, s["name"]) not in RAMP_ALPHA]
            ins = [x for x in ins if x not in ("ramp", "curves", "curve")] + [p for _, ps in RAMPS.get(name, []) for p, _, _ in ps]
            lines.append(f"| `{name}` | Cycles {label} | Cycles/{group} | {', '.join('`%s`' % x for x in ins)} | "
                         f"{', '.join('`%s`' % o['name'] for o in n['outputs'])} | {'Surface, Volume' if name in BOTH else ''} |")
    lines += ["", "Not exposed:", ""]
    for n in nodes:
        if n["name"] not in built:
            why = ("automatic type conversion" if n["name"].startswith("convert_") else
                   "internal (the delegate builds it)" if n["name"] in ("output", "aov_output", "mix_closure_weight") else
                   "world shader" if n["name"] == "background_shader" else "legacy duplicate of another node")
            lines.append(f"- `{n['name']}`: {why}")
    open(path, "w").write("\n".join(lines) + "\n")


def main():
    args = sys.argv[1:]
    tablepath = None
    if "--table" in args:
        i = args.index("--table")
        tablepath = args[i + 1]
        del args[i:i + 2]
    src, out, wanted = args[0], args[1], args[2:]
    nodes = json.load(open(src))["nodes"]
    by_name = {n["name"]: n for n in nodes}
    names = wanted or list(CATALOG)
    append = False
    for name in names:
        group, label = CATALOG[name]
        build(by_name[name], group, label).addHDAToFile(out, append)
        append = True
    if tablepath:
        table(nodes, set(names), tablepath)
    print("wrote %d nodes to %s" % (len(names), out))


main()
