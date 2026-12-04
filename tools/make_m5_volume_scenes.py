# python3 tools/make_m5_volume_scenes.py [scene ...]  -- writes the M05 volume test scenes that need no Houdini
# (plain USDA text, see m5_usd.py). The pyro scenes are made by make_m5_gap_scenes.py with hython.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m5_usd import *  # noqa: E402,F403

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")
BOX = "../M05_vdb_density/box.vdb"
SCENES = {}


def scene_fn(fn):
    SCENES[fn.__name__] = fn
    return fn


def write(name, text):
    folder = os.path.join(ROOT, name)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "scene.usda"), "w") as f:
        f.write(text.replace('"t.exr"', f'"{name}.exr"'))
    print("wrote", name)


def absorber(name, k=0.5):
    """kma_volume absorbing k * density (the usual Karma way of reading the density grid)."""
    nodes = density_node(name)
    nodes += shader("a", name, "ND_multiply_color3FA",
                    f"                color3f inputs:in1 = ({k}, {k}, {k})\n"
                    f"                float inputs:in2.connect = </World/Materials/{name}/d.outputs:out>\n"
                    "                color3f outputs:out")
    return kmat(name, absorption="a.outputs:out", nodes=nodes)


def primvar(kind, name, value, extra=""):
    return f'\n        {kind} primvars:{name} = {value} (interpolation = "constant")'


@scene_fn
def M05_volume_properties():
    """Four boxes seen at 16 px per unit: linear (default), Karma point filter, Cycles cubic interpolation,
    and a uniform-volume cube (primvars:karma:object:volumeuniform* set, absorption 0.1 per unit)."""
    mats = absorber("m") + kmat("uniform", extra_inputs="\n                color3f inputs:absorption = (0.1, 0.1, 0.1)")
    vols = [
        ("linear", "m", (-4.5, 0, 0), BOX, ["density"], ""),
        ("point", "m", (-1.5, 0, 0), BOX, ["density"],
         primvar("string", "karma:object:volumefilter", '"point"') +
         primvar("float", "karma:object:volumesteprate", "0.5") +
         primvar("float", "karma:object:volumequality", "2")),
        ("cubic", "m", (1.5, 0, 0), BOX, ["density"],
         primvar("string", "cycles:object:volume_interpolation_method", '"cubic"') +
         primvar("float", "cycles:object:volume_step_rate", "2")),
    ]
    fog = '''
    def Cube "fog" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        double size = 2
        bool[] primvars:karma:object:volumeuniform = [1] (interpolation = "constant")
        float[] primvars:karma:object:volumeuniformdensity = [0.2] (interpolation = "constant")
        int[] primvars:karma:object:volumeuniformsamples = [4] (interpolation = "constant")
        rel material:binding = </World/Materials/uniform>
        double3 xformOp:translate = (4.5, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
'''
    write("M05_volume_properties", scene(vols, mats, 12, (192, 64), extra=fog))


@scene_fn
def M05_default_volume():
    """Six slabs (the density-1 box of M05_vdb_density squashed along z, thickness 0.019 ... 1.52 units) twice, no
    backdrop: the top row has no volume material (default volume), the bottom row kma_volume with absorption =
    density. Karma 21's default volume extinguishes like that material (sigma 1.03)."""
    import re
    scales = (0.01, 0.05, 0.1, 0.2, 0.4, 0.8)
    vols = []
    for i, s in enumerate(scales):
        vols.append((f"d{i}", None, (-5 + 2 * i, 2, 0), BOX, ["density"], f"\n        double3 xformOp:scale = (1, 1, {s})"))
        vols.append((f"a{i}", "ref", (-5 + 2 * i, -2, 0), BOX, ["density"], f"\n        double3 xformOp:scale = (1, 1, {s})"))
    text = scene(vols, absorber("ref", 1.0), 12, (96, 64), backdrop=None)
    text = re.sub(r'uniform token\[\] xformOpOrder = \["xformOp:translate"\]\n(\s+)def OpenVDB',
                  r'uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]\n\1def OpenVDB', text)
    write("M05_default_volume", text)


@scene_fn
def M05_camera_in_fog():
    """The camera (z=0) sits inside a fog cube (size 20, absorption 0.1 per unit) with an emissive backdrop at
    z=-5: rays start in the medium and cross 5 units, transmittance exp(-0.5). The clipping range is set
    explicitly: the default near plane of 1 unit would start the rays one unit into the fog."""
    mats = kmat("fog", extra_inputs="\n                color3f inputs:absorption = (0.1, 0.1, 0.1)")
    fog = '''
    def Cube "inside" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        double size = 20
        bool[] primvars:karma:object:volumeuniform = [1] (interpolation = "constant")
        rel material:binding = </World/Materials/fog>
        double3 xformOp:translate = (0, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }
'''
    write("M05_camera_in_fog", scene([], mats, 12, (96, 32), extra=fog, cam_z=0, camera_extra="\n        float2 clippingRange = (0.01, 100000)"))


@scene_fn
def M05_vdb_velocity():
    """moving.vdb: a box of density 1 and size 0.9 with the velocity grid "vel" = (48, 0, 0) units per second, which
    is 2 units per frame at 24 fps. The shutter is open for one frame (-0.5 .. 0.5). Absorption 3 * density gives an
    opaque box seen against an emissive backdrop. Left: no velocity blur (primvars:karma:object:vblur absent), middle:
    primvars:karma:object:vblur = 1, right: vblur = 1 and primvars:karma:object:volumevblurscale = 0.5."""
    mats = absorber("m", 3.0)
    vdb = "moving.vdb"
    vols = [
        ("still", "m", (-6, 0, 0), vdb, ["density", "vel"], ""),
        ("blur", "m", (0, 0, 0), vdb, ["density", "vel"], primvar("int", "karma:object:vblur", "1")),
        ("half", "m", (6, 0, 0), vdb, ["density", "vel"],
         primvar("int", "karma:object:vblur", "1") + primvar("float", "karma:object:volumevblurscale", "0.5")),
    ]
    text = scene(vols, mats, 16, (128, 32), camera_extra="\n        double shutter:open = -0.5\n        double shutter:close = 0.5")
    text = text.replace("    renderSettingsPrimPath", "    startTimeCode = 2\n    endTimeCode = 2\n    timeCodesPerSecond = 24\n    renderSettingsPrimPath", 1)
    write("M05_vdb_velocity", text)


@scene_fn
def M05_houdini_velocity():
    """M05_vdb_velocity with the volumes of a Houdini geometry file: moving.bgeo.sc has density and the vector volume vel,
    which Houdini stores as three scalar volumes vel.x, vel.y, vel.z (the fields vel_x, vel_y, vel_z of the prim)."""
    mats = absorber("m", 3.0)
    grids = ["density", "vel_x", "vel_y", "vel_z"]
    bgeo = "moving.bgeo.sc"
    vols = [
        ("still", "m", (-6, 0, 0), bgeo, grids, ""),
        ("blur", "m", (0, 0, 0), bgeo, grids, primvar("int", "karma:object:vblur", "1")),
        ("half", "m", (6, 0, 0), bgeo, grids,
         primvar("int", "karma:object:vblur", "1") + primvar("float", "karma:object:volumevblurscale", "0.5")),
    ]
    text = scene(vols, mats, 16, (128, 32), camera_extra="\n        double shutter:open = -0.5\n        double shutter:close = 0.5")
    text = text.replace("    renderSettingsPrimPath", "    startTimeCode = 2\n    endTimeCode = 2\n    timeCodesPerSecond = 24\n    renderSettingsPrimPath", 1)
    text = text.replace("def OpenVDBAsset", "def HoudiniFieldAsset")
    for axis, index in (("x", 1), ("y", 2), ("z", 3)):
        text = text.replace(f'token fieldName = "vel_{axis}"', f'token fieldName = "vel.{axis}"\n            int fieldIndex = {index}')
    write("M05_houdini_velocity", text)


def volume_material(name, nodes, top):
    """A Material whose volume terminal is the output of node `top` (a MaterialX volumeshader) in `nodes`."""
    return f'''
        def Material "{name}"
        {{
            token outputs:volume.connect = </World/Materials/{name}/{top}.outputs:out>{nodes}
        }}'''


def node(name, mat, id_, inputs, out_type):
    body = "\n".join(f"                {line}" for line in inputs)
    return shader(name, mat, id_, f"{body}\n                {out_type} outputs:out")


@scene_fn
def M05_mtlx_volume():
    """MaterialX volume graphs (ND_volume with vdf / edf, ND_mix_vdf, ND_anisotropic_vdf, ND_multiply_volumeshaderF)
    on the density-1 box (1.9 long) in front of an emissive backdrop, one box per graph, 8 px per unit."""
    mats = ""

    def ref(m, n):
        return f"</World/Materials/{m}/{n}.outputs:out>"

    def density(m):
        return density_node(m)

    def scaled(m, name, k):
        return node(name, m, "ND_multiply_vector3FA", [f"vector3f inputs:in1 = ({k}, {k}, {k})", f"float inputs:in2.connect = {ref(m, 'd')}"], "vector3f")

    # 0: ND_volume(vdf = absorption 0.5 * density)
    m = "absorb"
    mats += volume_material(m, density(m) + scaled(m, "k", 0.5) +
                            node("vdf", m, "ND_absorption_vdf", [f"vector3f inputs:absorption.connect = {ref(m, 'k')}"], "VDF") +
                            node("vol", m, "ND_volume", [f"VDF inputs:vdf.connect = {ref(m, 'vdf')}"], "volumeshader"), "vol")
    # 1: ND_mix_vdf of absorption 1.0 * density and nothing, mix 0.5
    m = "mix"
    mats += volume_material(m, density(m) + scaled(m, "k", 1.0) +
                            node("a", m, "ND_absorption_vdf", [f"vector3f inputs:absorption.connect = {ref(m, 'k')}"], "VDF") +
                            node("z", m, "ND_absorption_vdf", ["vector3f inputs:absorption = (0, 0, 0)"], "VDF") +
                            node("mx", m, "ND_mix_vdf", [f"VDF inputs:fg.connect = {ref(m, 'a')}", f"VDF inputs:bg.connect = {ref(m, 'z')}", "float inputs:mix = 0.5"], "VDF") +
                            node("vol", m, "ND_volume", [f"VDF inputs:vdf.connect = {ref(m, 'mx')}"], "volumeshader"), "vol")
    # 2: ND_volume(edf = uniform_edf(colour * density))
    m = "emit"
    mats += volume_material(m, density(m) + node("k", m, "ND_multiply_color3FA", ["color3f inputs:in1 = (1, 0.5, 0)", f"float inputs:in2.connect = {ref(m, 'd')}"], "color3f") +
                            node("edf", m, "ND_uniform_edf", [f"color3f inputs:color.connect = {ref(m, 'k')}"], "EDF") +
                            node("vol", m, "ND_volume", [f"EDF inputs:edf.connect = {ref(m, 'edf')}"], "volumeshader"), "vol")
    # 3: ND_multiply_volumeshaderF(ND_volume(absorption 1.0 * density), 0.5)
    m = "scaled"
    mats += volume_material(m, density(m) + scaled(m, "k", 1.0) +
                            node("vdf", m, "ND_absorption_vdf", [f"vector3f inputs:absorption.connect = {ref(m, 'k')}"], "VDF") +
                            node("v0", m, "ND_volume", [f"VDF inputs:vdf.connect = {ref(m, 'vdf')}"], "volumeshader") +
                            node("vol", m, "ND_multiply_volumeshaderF", [f"volumeshader inputs:in1.connect = {ref(m, 'v0')}", "float inputs:in2 = 0.5"], "volumeshader"), "vol")
    vols = [(n, n, (-6 + 4 * i, 0, 0), BOX, ["density"], "") for i, n in enumerate(("absorb", "mix", "emit", "scaled"))]
    write("M05_mtlx_volume", scene(vols, mats, 16, (128, 32)))


@scene_fn
def M05_houdini_field():
    """A volume whose field is a HoudiniFieldAsset (density.bgeo.sc, made by make_volume_vdbs.py): the delegate
    cannot read .bgeo files, so it reports that and renders nothing for the volume."""
    mats = absorber("m", 3.0)
    vol = '''
    def Volume "houdini" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {
        rel material:binding = </World/Materials/m>
        rel field:density = </World/houdini/density>
        def HoudiniFieldAsset "density"
        {
            asset filePath = @./density.bgeo.sc@
            token fieldName = "density"
            int fieldIndex = 0
        }
    }
'''
    write("M05_houdini_field", scene([], mats, 8, (32, 32), extra=vol))


if __name__ == "__main__":
    for n in sys.argv[1:] or SCENES:
        SCENES[n]()
