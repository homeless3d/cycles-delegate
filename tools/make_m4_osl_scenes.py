#!/usr/bin/env python3
"""Writes the OSL scenes (docs/osl.md): M04_osl_source (shaders written in OSL, against analytic values; Karma 22 does not
run them) and M04_osl_mtlx (MaterialX definitions through MaterialXGenOsl, against the definition's formula).
The .oso of M04_osl_source is compiled here with the oslc of tools/build_osl.sh.
Usage: python3 tools/make_m4_osl_scenes.py"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from m4_grid import Case, N, ROOT, write  # noqa: E402

OSL = 'string cycles:shading_system = "osl"'


def source(name, asset=None, code=None, inputs=(), outputs=(("out", "token"),), spelling="osl"):
    """A shader authored by file or inline, with no info:id: the way a source shader reaches Hydra."""
    node = N(name, "", inputs, outputs)
    node.info = ['uniform token info:implementationSource = "%s"' % ("sourceAsset" if asset else "sourceCode")]
    if asset:
        node.info.append(f"uniform asset info:{spelling}:sourceAsset = @{asset}@")
    else:
        node.info.append('uniform string info:%s:sourceCode = "%s"' % (spelling, code.replace('"', '\\"').replace("\n", "\\n")))
    return node


def compile_oso(folder, name):
    """The .oso next to its .osl. LD_LIBRARY_PATH: oslc links Houdini's OIIO."""
    tag = "hfs21"
    env = dict(os.environ, LD_LIBRARY_PATH="/opt/hfs21.0/dsolib")
    osl = os.path.join(ROOT, "third_party", f"osl-1.13.12-{tag}")
    subprocess.run([os.path.join(osl, "bin", "oslc"), "-q", f"-I{osl}/share/OSL/shaders", "-o", f"{name}.oso", f"{name}.osl"],
                   cwd=folder, env=env, check=True, stderr=subprocess.DEVNULL)


def source_scene():
    folder = os.path.join(ROOT, "tests", "scenes", "M04_osl_source")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "ci.osl"), "w") as f:
        f.write("// A surface shader the usual way: it writes Ci and has no output.\n"
                "surface ci(color tint = color(1, 0, 1), float gain = 2.0)\n{\n    Ci = gain * tint * emission();\n}\n")
    with open(os.path.join(folder, "leaves.osl"), "w") as f:
        f.write("// Leaves with exit(), after Ci is set.\n"
                "surface leaves(color tint = color(1, 0, 1))\n{\n    Ci = tint * emission();\n"
                "    if (tint[0] > 0)\n        exit();\n    Ci = 0;\n}\n")
    with open(os.path.join(folder, "compiled.osl"), "w") as f:
        f.write("surface compiled(color tint = color(1, 0, 1))\n{\n    Ci = tint * emission();\n}\n")
    compile_oso(folder, "compiled")

    diffuse = "shader d(color c = 0.5, output closure color BSDF = 0)\n{\n    BSDF = c * diffuse(N);\n}\n"
    emit = "shader e(color c = 0, output closure color E = 0)\n{\n    E = c * emission();\n}\n"
    scale = "shader p(color a = 1, output color Cout = 0)\n{\n    Cout = a * 0.5;\n}\n"
    position = ('shader pos(output closure color E = 0)\n{\n    point o = transform("object", P);\n'
                "    E = color(o[0] / 1.8 + 0.5, o[1] / 1.8 + 0.5, 0) * emission();\n}\n")
    params = ('shader m(int mode = 0, string word = "a", float f = 0, vector vec = 0, output closure color E = 0)\n{\n'
              '    E = ((mode == 2 && word == "hello") ? color(f, vec[1], vec[2]) : color(1, 0, 1)) * emission();\n}\n')
    structs = ('#include "vector2.h"\n#include "color4.h"\n'
               "shader st(vector2 uv = {0, 0}, color4 c = {color(0), 0}, output closure color E = 0)\n{\n"
               "    E = color(uv.x, uv.y, c.a) * c.rgb * emission();\n}\n")
    texture = 'shader t(string file = "", output closure color E = 0)\n{\n    E = (color)texture(file, 0.25, 0.25, \"interp\", \"closest\") * emission();\n}\n'

    DEFAULT = (0.117, 0.277, 0.197)  # Karma's default surface of displayColor (0.2, 0.6, 0.4) under a dome of 1: 0.4 x colour + 0.037
    cases = [
        Case("ci_universal", [source("ss", asset="./ci.osl", inputs=[("tint", "color3f", (0.1, 0.3, 0.5))], outputs=[("surface", "token")])],
             "ss.surface", (0.2, 0.6, 1.0), surface=""),
        Case("ci_uppercase", [source("ss", asset="./ci.osl", spelling="OSL", inputs=[("tint", "color3f", (0.3, 0.1, 0.2))])],
             "ss.out", (0.6, 0.2, 0.4), surface=""),
        Case("oso_file", [source("ss", asset="./compiled.oso", inputs=[("tint", "color3f", (0.4, 0.1, 0.2))])],
             "ss.out", (0.4, 0.1, 0.2), surface=""),
        Case("exit_keeps_ci", [source("ss", asset="./leaves.osl", inputs=[("tint", "color3f", (0.6, 0.3, 0.1))])],
             "ss.out", (0.6, 0.3, 0.1), surface=""),
        Case("inline_diffuse", [source("ss", code=diffuse, inputs=[("c", "color3f", (0.25, 0.5, 0.75))])],
             "ss.out", (0.25, 0.5, 0.75), surface=""),
        Case("native_to_osl", [N("k", "ND_constant_color3", [("value", "color3f", (0.3, 0.7, 0.2))], [("out", "color3f")]),
                               source("ss", code=emit, inputs=[("c", "color3f", "@k")])],
             "ss.out", (0.3, 0.7, 0.2), surface=""),
        Case("osl_to_native", [source("p", code=scale, inputs=[("a", "color3f", (0.8, 0.4, 0.2))], outputs=[("Cout", "color3f")])],
             "p.Cout", (0.4, 0.2, 0.1)),
        Case("object_position", [source("ss", code=position)], "ss.out",
             samples=[(dx, dy, "(u, v, 0)") for dx, dy in ((-9, -9), (9, -9), (-9, 9), (9, 9), (0, 0))], surface=""),
        Case("parameter_types", [source("ss", code=params, inputs=[("mode", "int", 2), ("word", "string", "hello"), ("f", "float", 0.35),
                                                                   ("vec", "vector3f", (0.0, 0.55, 0.15))])],
             "ss.out", (0.35, 0.55, 0.15), surface=""),
        Case("struct_parameters", [source("ss", code=structs, inputs=[("uv", "float2", (0.5, 0.25)), ("c", "color4f", (1.0, 1.0, 0.5, 0.5))])],
             "ss.out", (0.5, 0.25, 0.25), surface=""),
        Case("osl_texture", [source("ss", code=texture, inputs=[("file", "asset", "../M04_uv_texture/quadrants.png")])],
             "ss.out", (1.0, 0.0, 0.0), surface=""),
        Case("missing_file", [source("ss", asset="./does_not_exist.osl")], "ss.out", DEFAULT, surface=""),
        Case("compile_error", [source("ss", code="shader bad { this is not OSL")], "ss.out", DEFAULT, surface=""),
        Case("neighbour", [N("op", "ND_constant_color3", [("value", "color3f", (0.3, 0.6, 0.9))], [("out", "color3f")]),
                           N("ss", "ND_standard_surface_surfaceshader", [("base_color", "color3f", "@op"), ("specular", "float", 0.0)],
                             [("out", "token")])], "op.out", (0.3, 0.6, 0.9), surface=""),
    ]
    cases[0].terminal, cases[0].terminal_output = "outputs:surface", "surface"
    cases[11].display = cases[12].display = (0.2, 0.6, 0.4)
    write("M04_osl_source", cases, 4, """
Shaders written in OSL: info:osl:sourceAsset (.osl, .oso, either spelling of the source type) and info:osl:sourceCode, with
cycles:shading_system osl. A surface that only writes Ci, closure outputs, connections to and from native nodes, the parameter
types. A file that is missing or does not compile gives the default surface. Karma 22 does not run these shaders ("Unhandled node
type"), so the expected values are what the shaders compute. The check also renders with SVM (every shader falls back) and asks for a
GPU (renders on the CPU with a warning). Generated by tools/make_m4_osl_scenes.py.""", settings=OSL, helpers="""
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import variant
here = os.path.dirname(os.path.abspath(__file__))
""", tail="""
meta = {a.name: a.value for a in oiio.ImageInput.open(sys.argv[1]).spec().extra_attribs}
assert "cpu" in meta["device"].lower() or os.environ.get("CYCLES_DEVICE"), meta["device"]

os.environ.pop("CYCLES_SHADING_SYSTEM", None)
img, _, log = variant.render(here, 'string cycles:shading_system = "svm"', tag="svm")
near(px(16, 16), 0.437, 0.03, "ci_universal with SVM: the default surface (white without a displayColor)")
near(px(48, 112), (0.3, 0.6, 0.9), 0.03, "a native material with SVM")
assert "needs cycles:shading_system osl" in log, "SVM must say why the OSL shader is not used"

os.environ.pop("CYCLES_DEVICE", None)
img, meta, log = variant.render(here, 'string cycles:device = "gpu"', tag="gpu")
near(px(16, 16), (0.2, 0.6, 1.0), 0.03, "OSL asking for a GPU")
assert "cpu" in meta["device"].lower(), meta["device"]
assert "runs on the CPU only" in log, "must warn that OSL does not run on the GPU"
""")


def mtlx_scene():
    def composite(name, node, inputs, want):
        return Case(name, [N("op", node, inputs, [("out", "color4f")])], "op.out", want)

    fg = ("fg", "color4f", (0.2, 0.1, 0.05, 0.5))
    bg = ("bg", "color4f", (0.8, 0.4, 0.2, 0.75))
    half = ("mix", "float", 0.5)
    k = N("k", "ND_constant_color4", [("value", "color4f", (0.2, 0.1, 0.05, 0.5))], [("out", "color4f")])
    premult = N("p", "ND_premult_color4", [("in", "color4f", (0.4, 0.8, 0.2, 0.5))], [("out", "color4f")])
    cases = [
        composite("over", "ND_over_color4", [fg, bg], (0.6, 0.3, 0.15)),                     # fg + bg (1 - fg.a)
        composite("over_mix", "ND_over_color4", [fg, bg, half], (0.7, 0.35, 0.175)),         # result mix + bg (1 - mix)
        composite("disjoint_under_one", "ND_disjointover_color4",
                  [("fg", "color4f", (0.2, 0.1, 0.05, 0.25)), ("bg", "color4f", (0.4, 0.2, 0.1, 0.5))], (0.6, 0.3, 0.15)),  # fg + bg, a sum <= 1
        composite("disjoint_over_one", "ND_disjointover_color4", [fg, bg], (0.73333, 0.36667, 0.18333)),  # fg + bg (1 - fg.a) / bg.a
        composite("in", "ND_in_color4", [fg, bg], (0.15, 0.075, 0.0375)),                    # fg bg.a
        composite("out", "ND_out_color4", [fg, bg], (0.05, 0.025, 0.0125)),                  # fg (1 - bg.a)
        composite("mask", "ND_mask_color4", [fg, bg], (0.4, 0.2, 0.1)),                      # bg fg.a
        composite("matte", "ND_matte_color4", [fg, bg], (0.5, 0.25, 0.125)),                 # fg fg.a + bg (1 - fg.a)
        composite("premult", "ND_premult_color4", [("in", "color4f", (0.4, 0.8, 0.2, 0.5))], (0.2, 0.4, 0.1)),
        composite("unpremult", "ND_unpremult_color4", [("in", "color4f", (0.2, 0.4, 0.1, 0.5))], (0.4, 0.8, 0.2)),
        Case("from_native_constant", [k, N("op", "ND_over_color4", [("fg", "color4f", "@k"), bg], [("out", "color4f")])], "op.out", (0.6, 0.3, 0.15)),
        # n ~ (-k / 16, 0, 1) for a height k u: the 1/16 is in the definition. Encoded n * 0.5 + 0.5, for k = 8.
        Case("heighttonormal", [N("uv", "ND_texcoord_vector2", [], [("out", "float2")]),
                                N("u", "ND_separate2_vector2", [("in", "float2", "@uv")], [("outx", "float"), ("outy", "float")]),
                                N("h", "ND_multiply_float", [("in1", "float", "@u.outx"), ("in2", "float", 8.0)], [("out", "float")]),
                                N("op", "ND_heighttonormal_vector3", [("in", "float", "@h")], [("out", "vector3f")]),
                                N("c", "ND_convert_vector3_color3", [("in", "vector3f", "@op")], [("out", "color3f")])], "c.out", stats={}),
        Case("chain_keeps_alpha", [premult, N("op", "ND_over_color4", [("fg", "color4f", "@p"), bg], [("out", "color4f")])], "op.out", (0.6, 0.6, 0.2)),
    ]
    write("M04_osl_mtlx", cases, 4, """
MaterialX definitions with no Cycles equivalent, through MaterialXGenOsl: the compositing nodes on color4, which need the alpha the
native graph does not carry. With cycles:shading_system osl; with SVM they stay untranslated as before. Expected values are the formula of
each definition, written beside the case in tools/make_m4_osl_scenes.py. Generated by tools/make_m4_osl_scenes.py.""", settings=OSL, tail="""
# Houdini 21's heighttonormal is left untranslated, black like any such node: it would lean the wrong way (docs/osl.md)
import os
if os.environ.get("HFS", "").rstrip("/").split("/")[-1].startswith("hfs21"):
    near(px(112, 80), 0.0, 0.03, 'heighttonormal, untranslated in Houdini 21')
else:
    near(px(112, 80), (0.2764, 0.5, 0.9472), 0.03, 'heighttonormal')
""")


def mtlx_22_scene():
    flake = [("id", "int"), ("rand", "float"), ("presence", "float"), ("flakenormal", "vector3f")]

    def shown(name, node, inputs, out, convert, stats):
        return Case(name, [N("op", node, inputs, flake if "flake" in node else [("out", out[1])]),
                           N("c", convert, [("in", out[1], f"@op.{out[0]}")], [("out", "color3f")])], "c.out", stats=stats)

    rand = ("rand", "float")
    normal = ("flakenormal", "vector3f")
    to_color = "ND_convert_float_color3"
    vector = "ND_convert_vector3_color3"
    quads = "../M03_rect_flip_xy/quads.exr"
    cases = [
        shown("flake2d_rand", "ND_flake2d", [("size", "float", 0.05)], rand, to_color, {"mean": (0.28, 0.38), "std": (0.2, 0.42)}),
        shown("flake2d_normal", "ND_flake2d", [("size", "float", 0.05)], normal, vector,
              {"mean": [(-0.03, 0.04), (-0.03, 0.04), (0.97, 1.03)]}),
        shown("flake3d_rand", "ND_flake3d", [("size", "float", 0.05)], rand, to_color, {"mean": (0.19, 0.29), "std": (0.15, 0.4)}),
        shown("hextilednormal", "ND_hextilednormalmap_vector3",
              [("file", "asset", "../M04_normal_map_curved/bump.png"), ("tiling", "float2", (2.0, 2.0))], ("out", "vector3f"), vector,
              {"mean": [(0.08, 0.22), (0.08, 0.2), (0.82, 0.92)]}),
        Case("hextiled", [N("op", "ND_hextiledimage_color3", [("file", "asset", quads), ("tiling", "float2", (2.0, 2.0))], [("out", "color3f")])],
             "op.out", stats={"std": (0.002, 2.0)}),
    ]
    write("M04_osl_mtlx_22", cases, 4, """
MaterialX definitions that Houdini 22's libraries have and Houdini 21's do not (the check does not apply on 21): flake2d, flake3d,
hextiledimage, hextilednormalmap, through MaterialXGenOsl with cycles:shading_system osl. They are random patterns, so the check is on
statistics, against ranges around Karma 22's; hextiledimage only has to show a pattern, its colours do not match Karma's (docs/osl.md). Generated by tools/make_m4_osl_scenes.py.""", settings=OSL, helpers="""
import os
if not os.environ.get("HFS", "").rstrip("/").split("/")[-1].startswith("hfs22"):
    print("M04_osl_mtlx_22 skipped: these definitions are not in this Houdini's libraries")
    sys.exit(0)
""")


if __name__ == "__main__":
    source_scene()
    mtlx_scene()
    mtlx_22_scene()
