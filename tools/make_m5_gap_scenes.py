# hython tools/make_m5_gap_scenes.py [scene ...]  -- writes the Karma pyro shader scenes of the M05 gaps.
# The pyro material is made by Houdini itself (a materiallibrary with a kma_pyroshader VOP, whose
# expansion into MaterialX nodes is what husk hands to the delegate), then the camera, the volume and
# the render settings are added with the USD API and the customData Houdini adds is removed.
import os
import sys
import hou
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, UsdVol

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes")


def pyro_materials(path_prefix, materials, aovs=()):
    """Exports /<path_prefix><name> Materials with a kma_pyroshader set to {name: (parms, ramps)}. `aovs` lists
    (shader output, AOV name) pairs: each gets a Karma AOV 2.0 node wired to the material output, as an artist does."""
    stage = hou.node("/stage")
    for n in stage.children():
        n.destroy()
    lib = stage.createNode("materiallibrary", "lib")
    for i, (name, (parms, ramps)) in enumerate(materials.items(), 1):
        sub = lib.createNode("subnet", name)
        sub.setMaterialFlag(True)
        shader = sub.createNode("kma_pyroshader", "kma_pyroshader1")
        sub.node("suboutput1").setInput(0, shader)
        for j, (output, aov) in enumerate(aovs, 1):
            node = sub.createNode("kma_aov::2.0", aov)
            node.setInput(0, shader, shader.outputNames().index(output))
            node.parm("name").set(aov)
            sub.node("suboutput1").setInput(j, node, 0)
        for parm, value in parms.items():
            assert shader.parmTuple(parm) is not None, parm
            shader.parmTuple(parm).set(value if isinstance(value, (tuple, list)) else (value,))
        for parm, (keys, values) in (ramps or {}).items():
            shader.parm(parm).set(hou.Ramp([hou.rampBasis.Linear] * len(keys), keys, values))
    lib.parm("fillmaterials").pressButton()
    for i, name in enumerate(materials, 1):
        lib.parm(f"matpath{i}").set(path_prefix + name)
    lib.setDisplayFlag(True)
    lib.cook(force=True)
    assert not lib.errors(), lib.errors()
    return lib.stage()


def finish(lop_stage, name, build):
    """Copies the Houdini stage into a new layer, lets `build(stage)` add the rest and writes the scene."""
    stage = Usd.Stage.CreateInMemory()
    stage.GetRootLayer().TransferContent(lop_stage.Flatten())
    layer = stage.GetRootLayer()
    if "HoudiniLayerInfo" in layer.rootPrims:
        del layer.rootPrims["HoudiniLayerInfo"]
    top(stage)
    build(stage)

    def clean(spec):
        if spec.HasInfo("customData"):
            spec.ClearInfo("customData")
        for child in spec.nameChildren:
            clean(child)
        for attr in spec.attributes:
            if attr.HasInfo("customData"):
                attr.ClearInfo("customData")

    for spec in layer.rootPrims:
        clean(spec)
    layer.defaultPrim = "World"
    folder = os.path.join(ROOT, name)
    os.makedirs(folder, exist_ok=True)
    layer.Export(os.path.join(folder, "scene.usda"))
    print("wrote", name)


def render_prims(stage, name, res=(32, 32), samples=256, aovs=()):
    stage.DefinePrim("/Render", "Scope")
    rs = stage.DefinePrim("/Render/settings", "RenderSettings")
    rs.CreateRelationship("camera").SetTargets([Sdf.Path("/World/cam")])
    rs.CreateAttribute("resolution", Sdf.ValueTypeNames.Int2).Set(Gf.Vec2i(*res))
    for attr in ("karma:global:pathtracedsamples", "karma:global:samplesperpixel", "samples"):
        rs.CreateAttribute(attr, Sdf.ValueTypeNames.Int).Set(samples)
    rs.CreateRelationship("products").SetTargets([Sdf.Path("/Render/product")])
    prod = stage.DefinePrim("/Render/product", "RenderProduct")
    prod.CreateAttribute("productName", Sdf.ValueTypeNames.Token).Set(name + ".exr")
    prod.CreateRelationship("orderedVars").SetTargets([Sdf.Path("/Render/color")])
    var = stage.DefinePrim("/Render/color", "RenderVar")
    var.CreateAttribute("dataType", Sdf.ValueTypeNames.Token, custom=False).Set("color4f")
    var.CreateAttribute("sourceName", Sdf.ValueTypeNames.String, custom=False).Set("color")
    var.CreateAttribute("sourceType", Sdf.ValueTypeNames.Token, custom=False).Set("raw")
    var.CreateAttribute("driver:parameters:aov:husk:name", Sdf.ValueTypeNames.String).Set("color")
    for aov in aovs:  # the material's raw AOVs, as the vars the Material Library writes for a Karma AOV 2.0 node
        var = stage.DefinePrim(f"/Render/{aov}", "RenderVar")
        var.CreateAttribute("dataType", Sdf.ValueTypeNames.Token, custom=False).Set("vector3f")
        var.CreateAttribute("sourceName", Sdf.ValueTypeNames.String, custom=False).Set(aov)
        var.CreateAttribute("sourceType", Sdf.ValueTypeNames.Token, custom=False).Set("raw")
        var.CreateAttribute("driver:parameters:aov:name", Sdf.ValueTypeNames.String).Set(aov)
        var.CreateAttribute("driver:parameters:aov:format", Sdf.ValueTypeNames.Token).Set("float3")
        prod.GetRelationship("orderedVars").AddTarget(Sdf.Path(f"/Render/{aov}"))
    stage.GetRootLayer().pseudoRoot.SetInfo("renderSettingsPrimPath", "/Render/settings")


def camera_prim(stage, aperture=40, z=10):
    """Orthographic camera; USD apertures are in tenths of a scene unit."""
    cam = UsdGeom.Camera.Define(stage, "/World/cam")
    cam.CreateProjectionAttr("orthographic")
    cam.CreateHorizontalApertureAttr(aperture)
    cam.CreateVerticalApertureAttr(aperture)
    cam.CreateFocalLengthAttr(50)
    cam.AddTranslateOp().Set(Gf.Vec3d(0, 0, z))


def backdrop_prim(stage, z=-5, emission=(1, 1, 1)):
    """A big emissive quad behind the volumes (the only light of the transmittance scenes)."""
    mat = UsdShade.Material.Define(stage, "/World/Materials/backdrop")
    shader = UsdShade.Shader.Define(stage, "/World/Materials/backdrop/surf")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0, 0, 0))
    shader.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*emission))
    mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    quad = UsdGeom.Mesh.Define(stage, "/World/backdrop")
    quad.CreateFaceVertexCountsAttr([4])
    quad.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    quad.CreatePointsAttr([(-30, -30, z), (30, -30, z), (30, 30, z), (-30, 30, z)])
    quad.CreateSubdivisionSchemeAttr("none")
    UsdShade.MaterialBindingAPI.Apply(quad.GetPrim()).Bind(mat)


def dark_light(stage):
    """A black distant light: Karma adds a headlight to scenes without lights, which would light the
    volumes; the transmittance and emission scenes want only the emissive backdrop."""
    from pxr import UsdLux
    light = UsdLux.DistantLight.Define(stage, "/World/dark")
    light.CreateIntensityAttr(0.0)


def volume_prim(stage, path, vdb, grids, material=None, translate=None):
    vol = UsdVol.Volume.Define(stage, path)
    if material:
        UsdShade.MaterialBindingAPI.Apply(vol.GetPrim()).Bind(UsdShade.Material(stage.GetPrimAtPath(material)))
    if translate:
        vol.AddTranslateOp().Set(Gf.Vec3d(*translate))
    for g in grids:
        asset = UsdVol.OpenVDBAsset.Define(stage, f"{path}/{g}")
        asset.CreateFilePathAttr(Sdf.AssetPath(vdb))
        asset.CreateFieldNameAttr(g)
        vol.CreateFieldRelationship(g, f"{path}/{g}")
    return vol


def top(stage):
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, "Y")


SCENES = {}


def scene(fn):
    SCENES[fn.__name__] = fn
    return fn


FIRE_VDB = "../M05_vdb_fire/fire.vdb"
FIRE_GRIDS = ["density", "temperature", "flame"]
BOX_VDB = "../M05_vdb_density/box.vdb"


@scene
def M05_pyro():
    """Three spheres (radius 1, density 0..1 from the surface to the centre, temperature 0..2): smoke
    with a density ramp, smoke with colour and density scale, fire with a blackbody colour."""
    materials = {
        "smoke": ({"smokecolor": (0.1, 0.1, 0.1), "density_remapmode": 1, "densityscale": 2.0},
                  {"densityramp": ([0.0, 1.0], [0.0, 1.0])}),
        "fire": ({"enablesmoke": 0, "enablefire": 1, "firecolormode": 1, "fireintscale": 1.0, "fireintmode": 0,
                  "firetempscale": 2500.0}, {}),
        "tinted": ({"smokecolor": (0.1, 0.1, 0.1), "absorpcolor": (1.0, 0.5, 0.25), "densityscale": 1.0}, {}),
    }
    lop = pyro_materials("/World/Materials/", materials)

    def build(stage):
        camera_prim(stage, 120)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(40.0)
        for x, name in ((-3, "smoke"), (0, "fire"), (3, "tinted")):
            volume_prim(stage, f"/World/{name}", FIRE_VDB, FIRE_GRIDS, f"/World/Materials/{name}", (x, 0, 0))
        backdrop_prim(stage)
        dark_light(stage)
        render_prims(stage, "M05_pyro", (96, 32))

    finish(lop, "M05_pyro", build)


@scene
def M05_pyro_shadow():
    """Two smoke spheres in front of a floor lit by a tilted distant light, shadow density 1 (left) and 0.2 (right): the pyro
    shader's shadow branch (ray:isshadowray) gives the shadow rays their own absorption (shadowint)."""
    materials = {
        "dense": ({"smokecolor": (0.1, 0.1, 0.1), "densityscale": 3.0, "shadowint": 1.0}, {}),
        "light": ({"smokecolor": (0.1, 0.1, 0.1), "densityscale": 3.0, "shadowint": 0.2}, {}),
    }
    lop = pyro_materials("/World/Materials/", materials)

    def build(stage):
        from pxr import UsdLux
        camera_prim(stage, 160)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(80.0)
        volume_prim(stage, "/World/dense", FIRE_VDB, FIRE_GRIDS, "/World/Materials/dense", (-4, 0, 0))
        volume_prim(stage, "/World/light", FIRE_VDB, FIRE_GRIDS, "/World/Materials/light", (2, 0, 0))
        floor = UsdGeom.Mesh.Define(stage, "/World/floor")
        floor.CreateFaceVertexCountsAttr([4])
        floor.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
        floor.CreatePointsAttr([(-30, -30, -3), (30, -30, -3), (30, 30, -3), (-30, 30, -3)])
        floor.CreateSubdivisionSchemeAttr("none")
        floor.CreateDisplayColorPrimvar().Set([(0.8, 0.8, 0.8)])
        sun = UsdLux.DistantLight.Define(stage, "/World/sun")
        sun.CreateIntensityAttr(10000.0)
        # the light travels along -z tilted towards +x: shadows fall 2.4 units to the right at the floor 3 units behind
        xf = UsdGeom.Xformable(sun.GetPrim())
        xf.AddRotateYOp().Set(-38.66)
        render_prims(stage, "M05_pyro_shadow", (128, 64))

    finish(lop, "M05_pyro_shadow", build)


def kma_volume_material(stage, path, scattering, **inputs):
    """A Material with a kma_volume whose scattering is `scattering` x the density field, plus the given inputs."""
    mat = UsdShade.Material.Define(stage, path)
    density = UsdShade.Shader.Define(stage, f"{path}/density")
    density.CreateIdAttr("ND_geompropvalue_float")
    density.CreateInput("geomprop", Sdf.ValueTypeNames.String).Set("density")
    scaled = UsdShade.Shader.Define(stage, f"{path}/scaled")
    scaled.CreateIdAttr("ND_multiply_color3FA")
    scaled.CreateInput("in1", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(scattering))
    scaled.CreateInput("in2", Sdf.ValueTypeNames.Float).ConnectToSource(density.ConnectableAPI(), "out")
    vol = UsdShade.Shader.Define(stage, f"{path}/vol")
    vol.CreateIdAttr("kma_volume")
    vol.CreateInput("scattering", Sdf.ValueTypeNames.Color3f).ConnectToSource(scaled.ConnectableAPI(), "out")
    for name, value in inputs.items():
        vol.CreateInput(name, Sdf.ValueTypeNames.Int if isinstance(value, int) else Sdf.ValueTypeNames.Float).Set(value)
    mat.CreateVolumeOutput("kma").ConnectToSource(vol.ConnectableAPI(), "out")


@scene
def M05_extinction_modifier():
    """kma_volume's extinctionmodifier (and the pyro shader's Extinction Falloff, which feeds it) on boxes of scattering 2
    (albedo 1) lit by a distant light, volume limit 2. Start level 1 changes only the scattered rays, 0 the camera ray too."""
    cases = [("base", {}), ("m05", {"extinctionmodifier": 0.5, "modifierstartlevel": 1}),
             ("m1", {"extinctionmodifier": 1.0, "modifierstartlevel": 1}), ("m2", {"extinctionmodifier": 2.0, "modifierstartlevel": 1}),
             ("mneg", {"extinctionmodifier": -0.5, "modifierstartlevel": 1}), ("m1s0", {"extinctionmodifier": 1.0, "modifierstartlevel": 0})]
    pyro = {"smokecolor": (1.0, 1.0, 1.0), "densityscale": 2.0, "extinctionfalloff": 1.0, "startlevel": 1}
    lop = pyro_materials("/World/Materials/", {"pyro": (pyro, {}), "pyrobase": (dict(pyro, extinctionfalloff=0.0), {})})

    def build(stage):
        from pxr import UsdLux
        names = [c[0] for c in cases] + ["pyro", "pyrobase"]
        n = len(names)
        camera_prim(stage, 25 * n)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        for name, inputs in cases:
            kma_volume_material(stage, f"/World/Materials/{name}", (2.0, 2.0, 2.0), **inputs)
        for i, name in enumerate(names):
            volume_prim(stage, f"/World/{name}", BOX_VDB, ["density"], f"/World/Materials/{name}", (2.5 * i - 1.25 * (n - 1), 0, 0))
        sun = UsdLux.DistantLight.Define(stage, "/World/sun")
        sun.CreateIntensityAttr(1.0)
        sun.CreateAngleAttr(0.53)
        sun.CreateNormalizeAttr(True)
        UsdGeom.Xformable(sun.GetPrim()).AddRotateXYZOp().Set(Gf.Vec3f(-20, 25, 0))
        render_prims(stage, "M05_extinction_modifier", (40 * n, 40))
        settings = stage.GetPrimAtPath("/Render/settings")
        settings.CreateAttribute("karma:object:volumelimit", Sdf.ValueTypeNames.Float).Set(2)  # Karma's Volume Limit
        settings.CreateAttribute("cycles:max_volume_bounces", Sdf.ValueTypeNames.Int).Set(2)

    finish(lop, "M05_extinction_modifier", build)


@scene
def M05_pyro_fireintmode():
    """The pyro shader's Fire Scale Mode: range (0) and ramp (1, the default) with the default identity ramp, and ramp
    with a curved intensity ramp, on fire-only spheres (temperature 0..2) in front of an emissive backdrop of 1."""
    fire = {"enablesmoke": 0, "enablefire": 1, "firecolormode": 1, "fireintscale": 1.0, "firetempscale": 2500.0}
    materials = {
        "range": (dict(fire, fireintmode=0), {}),
        "ramp": (dict(fire, fireintmode=1), {}),
        "curve": (dict(fire, fireintmode=1), {"fireintramp": ([0.0, 0.5, 1.0], [0.0, 0.1, 1.0])}),
    }
    lop = pyro_materials("/World/Materials/", materials)

    def build(stage):
        camera_prim(stage, 120)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(40.0)
        for x, name in ((-4, "range"), (0, "ramp"), (4, "curve")):
            volume_prim(stage, f"/World/{name}", FIRE_VDB, FIRE_GRIDS, f"/World/Materials/{name}", (x, 0, 0))
        backdrop_prim(stage)
        dark_light(stage)
        render_prims(stage, "M05_pyro_fireintmode", (96, 32), samples=1024)

    finish(lop, "M05_pyro_fireintmode", build)


PYRO_AOVS = (("aov_fire", "pyro_fire"), ("aov_scatter", "pyro_scatter"))


@scene
def M05_pyro_aovs():
    """The pyro shader's AOV outputs (aov_fire, aov_scatter) through Karma AOV 2.0 nodes, on three spheres in front of a
    black backdrop: fire alone (no smoke), fire in smoke, scatter emission in smoke."""
    fire = {"enablefire": 1, "firecolormode": 1, "fireintscale": 1.0, "fireintmode": 0, "firetempscale": 2500.0}
    materials = {
        "fire": (dict(fire, enablesmoke=0), {}),
        "smokefire": (dict(fire, smokecolor=(0.1, 0.1, 0.1), densityscale=2.0), {}),
        "scatter": ({"smokecolor": (0.1, 0.1, 0.1), "densityscale": 2.0, "enablescatter": 1, "scatterint": 2.0,
                     "scatterenablemask": 0, "scattersignature": 0}, {}),
    }
    lop = pyro_materials("/World/Materials/", materials, PYRO_AOVS)

    def build(stage):
        for name in materials:  # the vars the Material Library made: render_prims writes the ones the product uses
            stage.RemovePrim(f"/World/Materials/{name}/Vars")
        stage.RemovePrim("/Render")
        camera_prim(stage, 120)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(40.0)
        for x, name in ((-3, "fire"), (0, "smokefire"), (3, "scatter")):
            vol = volume_prim(stage, f"/World/{name}", FIRE_VDB, FIRE_GRIDS, f"/World/Materials/{name}", (x, 0, 0))
        # the scatter emission reads a float field named `scatter`: the flame grid under that name
        asset = UsdVol.OpenVDBAsset.Define(stage, "/World/scatter/scatter")
        asset.CreateFilePathAttr(Sdf.AssetPath(FIRE_VDB))
        asset.CreateFieldNameAttr("flame")
        vol.CreateFieldRelationship("scatter", "/World/scatter/scatter")
        backdrop_prim(stage, emission=(0, 0, 0))
        dark_light(stage)
        render_prims(stage, "M05_pyro_aovs", (96, 32), aovs=[a for _, a in PYRO_AOVS])

    finish(lop, "M05_pyro_aovs", build)


def write_scene(name, build):
    """A scene made with the USD API alone (no Houdini nodes): `build(stage)` fills it."""
    stage = Usd.Stage.CreateInMemory()
    top(stage)
    UsdGeom.Xform.Define(stage, "/World")
    build(stage)
    stage.GetRootLayer().defaultPrim = "World"
    folder = os.path.join(ROOT, name)
    os.makedirs(folder, exist_ok=True)
    stage.GetRootLayer().Export(os.path.join(folder, "scene.usda"))
    print("wrote", name)


def constant_color(stage, path, value):
    shader = UsdShade.Shader.Define(stage, path)
    shader.CreateIdAttr("ND_constant_color3")
    shader.CreateInput("value", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*value))
    shader.CreateOutput("out", Sdf.ValueTypeNames.Color3f)
    return shader


def aov_volume_material(stage, path, absorption, aov=None, material_output=False, shader_input=True):
    """kma_volume absorbing `absorption` x density; `aov` is a constant written to the AOV `probe` the way a Karma AOV 2.0 node
    does it (an `aov:probe` input of the shader; the Material output of the same name alone writes nothing in Karma)."""
    mat = UsdShade.Material.Define(stage, path)
    density = UsdShade.Shader.Define(stage, f"{path}/density")
    density.CreateIdAttr("ND_geompropvalue_float")
    density.CreateInput("geomprop", Sdf.ValueTypeNames.String).Set("density")
    scaled = UsdShade.Shader.Define(stage, f"{path}/scaled")
    scaled.CreateIdAttr("ND_multiply_color3FA")
    scaled.CreateInput("in1", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(absorption))
    scaled.CreateInput("in2", Sdf.ValueTypeNames.Float).ConnectToSource(density.ConnectableAPI(), "out")
    vol = UsdShade.Shader.Define(stage, f"{path}/vol")
    vol.CreateIdAttr("kma_volume")
    vol.CreateInput("absorption", Sdf.ValueTypeNames.Color3f).ConnectToSource(scaled.ConnectableAPI(), "out")
    if aov is not None:
        value = constant_color(stage, f"{path}/aovval", aov)
        if shader_input:
            vol.CreateInput("aov:probe", Sdf.ValueTypeNames.Color3f).ConnectToSource(value.ConnectableAPI(), "out")
        if material_output:
            mat.CreateOutput("probe", Sdf.ValueTypeNames.Color3f).ConnectToSource(value.ConnectableAPI(), "out")
    mat.CreateVolumeOutput("kma").ConnectToSource(vol.ConnectableAPI(), "out")


def probe_var_color3(stage):
    """The AOV `probe` as the Material Library writes the var of a colour Karma AOV 2.0 node."""
    var = stage.GetPrimAtPath("/Render/probe")
    var.GetAttribute("dataType").Set("color3f")
    var.GetAttribute("driver:parameters:aov:format").Set("color3f")


@scene
def M05_volume_aov_overlap():
    """AOVs of overlapping volumes: box VDBs absorbing 1 x density (rays cross 1.9 units) in front of a black backdrop; the AOV
    `probe` is red for material `a`: a alone, a and b (no AOV) in the same place, a and g (green AOV) in the same place."""
    def build(stage):
        M = "/World/Materials/"
        aov_volume_material(stage, M + "a", 1.0, (1, 0, 0))
        aov_volume_material(stage, M + "b", 1.0)
        aov_volume_material(stage, M + "g", 1.0, (0, 1, 0))
        camera_prim(stage, 75)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        for name, mats, x in (("alone", ("a",), -2.5), ("withb", ("a", "b"), 0.0), ("withg", ("a", "g"), 2.5)):
            for m in mats:
                volume_prim(stage, f"/World/{name}_{m}", BOX_VDB, ["density"], M + m, (x, 0, 0))
        backdrop_prim(stage, emission=(0, 0, 0))
        dark_light(stage)
        render_prims(stage, "M05_volume_aov_overlap", (120, 40), aovs=["probe"])

    write_scene("M05_volume_aov_overlap", build)


def karma_aov_surface(name, osl=False):
    """Karma AOV 2.0 on surfaces (an `aov:probe` input of the surface shader, as a Karma Material Builder writes it) and on
    volumes, five columns of 2 x 2 units, 16 px per unit, under a dome of 1: an opaque quad writing (0.2, 0.5, 0.8); a quad of
    opacity 0.5 writing red in front of an opaque one writing green; a glass quad (transmission 1) writing red in front of
    the green one; a box VDB absorbing 1 x density with only the Material output `probe` (Karma writes nothing for it); the
    same box with the kma_volume input."""
    def surface(stage, path, aov, base=(0.5, 0.5, 0.5), opacity=None, transmission=None):
        mat = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, f"{path}/std")
        shader.CreateIdAttr("ND_standard_surface_surfaceshader")
        shader.CreateInput("base_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*base))
        if opacity is not None:
            shader.CreateInput("opacity", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(opacity))
        if transmission is not None:
            shader.CreateInput("transmission", Sdf.ValueTypeNames.Float).Set(transmission)
        mat.CreateSurfaceOutput("kma").ConnectToSource(shader.ConnectableAPI(), "out")
        value = constant_color(stage, f"{path}/aovval", aov)
        shader.CreateInput("aov:probe", Sdf.ValueTypeNames.Color3f).ConnectToSource(value.ConnectableAPI(), "out")
        mat.CreateOutput("probe", Sdf.ValueTypeNames.Color3f).ConnectToSource(value.ConnectableAPI(), "out")

    def quad(stage, path, x, z, material):
        mesh = UsdGeom.Mesh.Define(stage, path)
        mesh.CreateFaceVertexCountsAttr([4])
        mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
        mesh.CreatePointsAttr([(x - 1, -1, z), (x + 1, -1, z), (x + 1, 1, z), (x - 1, 1, z)])
        mesh.CreateSubdivisionSchemeAttr("none")
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(UsdShade.Material(stage.GetPrimAtPath(material)))

    def build(stage):
        from pxr import UsdLux
        M = "/World/Materials/"
        surface(stage, M + "blue", (0.2, 0.5, 0.8))
        surface(stage, M + "green", (0, 1, 0))
        surface(stage, M + "half", (1, 0, 0), opacity=0.5)
        surface(stage, M + "glass", (1, 0, 0), base=(1, 1, 1), transmission=1.0)
        aov_volume_material(stage, M + "vout", 1.0, (1, 0, 0), material_output=True, shader_input=False)
        aov_volume_material(stage, M + "vin", 1.0, (1, 0, 0))
        camera_prim(stage, 125)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        quad(stage, "/World/opaque", -5, 0, M + "blue")
        quad(stage, "/World/half", -2.5, 1, M + "half")
        quad(stage, "/World/half_back", -2.5, 0, M + "green")
        quad(stage, "/World/glass", 0, 1, M + "glass")
        quad(stage, "/World/glass_back", 0, 0, M + "green")
        volume_prim(stage, "/World/vout", BOX_VDB, ["density"], M + "vout", (2.5, 0, 0))
        volume_prim(stage, "/World/vin", BOX_VDB, ["density"], M + "vin", (5, 0, 0))
        UsdLux.DomeLight.Define(stage, "/World/dome").CreateIntensityAttr(1.0)
        render_prims(stage, name, (200, 40), samples=64, aovs=["probe"])
        probe_var_color3(stage)
        if osl:
            stage.GetPrimAtPath("/Render/settings").CreateAttribute("cycles:shading_system", Sdf.ValueTypeNames.String).Set("osl")

    write_scene(name, build)


@scene
def M07_karma_aov_surface():
    karma_aov_surface("M07_karma_aov_surface")


@scene
def M07_karma_aov_surface_osl():
    """M07_karma_aov_surface with cycles:shading_system osl (Karma ignores the setting)."""
    karma_aov_surface("M07_karma_aov_surface_osl", osl=True)


@scene
def M05_modifier_levels():
    """kma_volume's modifiers per scattering level, boxes of scattering 2 (albedo 1) under the distant light of
    M05_extinction_modifier at volume limit 2, all from level 1: base, contributionmodifier 0.5 / 1.5 / 2, extinctionmodifier 1
    as a constant, linked to the density field (1 inside: the same value, not a constant), and a gradient 0 -> 2 across x."""
    cases = [("base", {}), ("c05", {"contributionmodifier": 0.5}), ("c15", {"contributionmodifier": 1.5}),
             ("c2", {"contributionmodifier": 2.0}), ("m1", {"extinctionmodifier": 1.0}), ("m1link", {}), ("mgrad", {})]

    def build(stage):
        from pxr import UsdLux
        M = "/World/Materials/"
        for name, inputs in cases:
            kma_volume_material(stage, M + name, (2.0, 2.0, 2.0), modifierstartlevel=1, **inputs)
        vol = UsdShade.Shader(stage.GetPrimAtPath(M + "m1link/vol"))
        vol.CreateInput("extinctionmodifier", Sdf.ValueTypeNames.Float).ConnectToSource(
            UsdShade.Shader(stage.GetPrimAtPath(M + "m1link/density")).ConnectableAPI(), "out")
        # 2 (x + 0.95) / 1.9 in object space: 0 on the left face of the box, 2 on the right one
        pos = UsdShade.Shader.Define(stage, M + "mgrad/pos")
        pos.CreateIdAttr("ND_position_vector3")
        pos.CreateInput("space", Sdf.ValueTypeNames.String).Set("object")
        x = UsdShade.Shader.Define(stage, M + "mgrad/x")
        x.CreateIdAttr("ND_extract_vector3")
        x.CreateInput("in", Sdf.ValueTypeNames.Vector3f).ConnectToSource(pos.ConnectableAPI(), "out")
        x.CreateInput("index", Sdf.ValueTypeNames.Int).Set(0)
        add = UsdShade.Shader.Define(stage, M + "mgrad/add")
        add.CreateIdAttr("ND_add_float")
        add.CreateInput("in1", Sdf.ValueTypeNames.Float).ConnectToSource(x.ConnectableAPI(), "out")
        add.CreateInput("in2", Sdf.ValueTypeNames.Float).Set(0.95)
        mul = UsdShade.Shader.Define(stage, M + "mgrad/mul")
        mul.CreateIdAttr("ND_multiply_float")
        mul.CreateInput("in1", Sdf.ValueTypeNames.Float).ConnectToSource(add.ConnectableAPI(), "out")
        mul.CreateInput("in2", Sdf.ValueTypeNames.Float).Set(2.0 / 1.9)
        UsdShade.Shader(stage.GetPrimAtPath(M + "mgrad/vol")).CreateInput(
            "extinctionmodifier", Sdf.ValueTypeNames.Float).ConnectToSource(mul.ConnectableAPI(), "out")
        n = len(cases)
        camera_prim(stage, 25 * n)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        for i, (name, _) in enumerate(cases):
            volume_prim(stage, f"/World/{name}", BOX_VDB, ["density"], M + name, (2.5 * i - 1.25 * (n - 1), 0, 0))
        sun = UsdLux.DistantLight.Define(stage, "/World/sun")
        sun.CreateIntensityAttr(1.0)
        sun.CreateAngleAttr(0.53)
        sun.CreateNormalizeAttr(True)
        UsdGeom.Xformable(sun.GetPrim()).AddRotateXYZOp().Set(Gf.Vec3f(-20, 25, 0))
        render_prims(stage, "M05_modifier_levels", (40 * n, 40), samples=1024)
        settings = stage.GetPrimAtPath("/Render/settings")
        settings.CreateAttribute("karma:object:volumelimit", Sdf.ValueTypeNames.Float).Set(2)
        settings.CreateAttribute("cycles:max_volume_bounces", Sdf.ValueTypeNames.Int).Set(2)

    write_scene("M05_modifier_levels", build)


@scene
def M05_modifiers_dome():
    """kma_volume's modifiers under a dome of 1, volume limit 6, boxes of scattering 2 (albedo 1): base, extinctionmodifier 1
    from level 1, contributionmodifier 0.5 from level 1, extinctionmodifier 1 from level 2. Karma lights volumes from its
    lights by next event estimation only, so under a dome the extinction modifier darkens the box (the shadow rays keep the
    level of their origin); emissive geometry instead is seen by the scattered rays, one level up, and brightens it."""
    cases = [("base", {}), ("m1", {"extinctionmodifier": 1.0, "modifierstartlevel": 1}),
             ("c05", {"contributionmodifier": 0.5, "modifierstartlevel": 1}),
             ("m1s2", {"extinctionmodifier": 1.0, "modifierstartlevel": 2})]

    def build(stage):
        from pxr import UsdLux
        M = "/World/Materials/"
        for name, inputs in cases:
            kma_volume_material(stage, M + name, (2.0, 2.0, 2.0), **inputs)
        n = len(cases)
        camera_prim(stage, 25 * n)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        for i, (name, _) in enumerate(cases):
            volume_prim(stage, f"/World/{name}", BOX_VDB, ["density"], M + name, (2.5 * i - 1.25 * (n - 1), 0, 0))
        UsdLux.DomeLight.Define(stage, "/World/dome").CreateIntensityAttr(1.0)
        render_prims(stage, "M05_modifiers_dome", (40 * n, 40), samples=1024)
        settings = stage.GetPrimAtPath("/Render/settings")
        settings.CreateAttribute("karma:object:volumelimit", Sdf.ValueTypeNames.Float).Set(6)
        settings.CreateAttribute("cycles:max_volume_bounces", Sdf.ValueTypeNames.Int).Set(6)

    write_scene("M05_modifiers_dome", build)


@scene
def M05_volume_emissive_geometry():
    """The boxes of M05_modifiers_dome lit only by emissive geometry (a sphere of radius 50 around everything, emission 1,
    not a light), volume limit 1. Karma's volumes see emissive geometry only through the rays they scatter while they may
    still scatter (at the default volume limit 0, not at all), so the extinction modifier brightens the box here."""
    cases = [("base", {}), ("m1", {"extinctionmodifier": 1.0, "modifierstartlevel": 1}),
             ("c05", {"contributionmodifier": 0.5, "modifierstartlevel": 1}),
             ("m1s2", {"extinctionmodifier": 1.0, "modifierstartlevel": 2})]

    def build(stage):
        M = "/World/Materials/"
        for name, inputs in cases:
            kma_volume_material(stage, M + name, (2.0, 2.0, 2.0), **inputs)
        n = len(cases)
        camera_prim(stage, 25 * n)
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(25.0)
        for i, (name, _) in enumerate(cases):
            volume_prim(stage, f"/World/{name}", BOX_VDB, ["density"], M + name, (2.5 * i - 1.25 * (n - 1), 0, 0))
        mat = UsdShade.Material.Define(stage, M + "sky")
        surf = UsdShade.Shader.Define(stage, M + "sky/surf")
        surf.CreateIdAttr("UsdPreviewSurface")
        surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0, 0, 0))
        surf.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(1, 1, 1))
        mat.CreateSurfaceOutput().ConnectToSource(surf.ConnectableAPI(), "surface")
        sky = UsdGeom.Sphere.Define(stage, "/World/sky")
        sky.CreateRadiusAttr(50.0)
        sky.CreateOrientationAttr("leftHanded")
        UsdShade.MaterialBindingAPI.Apply(sky.GetPrim()).Bind(mat)
        dark_light(stage)
        render_prims(stage, "M05_volume_emissive_geometry", (40 * n, 40), samples=1024)
        settings = stage.GetPrimAtPath("/Render/settings")
        settings.CreateAttribute("karma:object:volumelimit", Sdf.ValueTypeNames.Float).Set(1)
        settings.CreateAttribute("cycles:max_volume_bounces", Sdf.ValueTypeNames.Int).Set(1)

    write_scene("M05_volume_emissive_geometry", build)


@scene
def _tmp():
    """Scratch probe (not a test)."""
    import json
    materials = json.loads(os.environ["PROBE"])
    materials = {k: (v[0], {n: tuple(r) for n, r in v[1].items()}) for k, v in materials.items()}
    lop = pyro_materials("/World/Materials/", materials)

    def build(stage):
        camera_prim(stage, 40 * len(materials))
        stage.GetPrimAtPath("/World/cam").GetAttribute("verticalAperture").Set(40.0)
        for i, name in enumerate(materials):
            volume_prim(stage, f"/World/{name}", FIRE_VDB, FIRE_GRIDS, f"/World/Materials/{name}", (4 * i - 2 * (len(materials) - 1), 0, 0))
        backdrop_prim(stage)
        dark_light(stage)
        render_prims(stage, "_tmp", (32 * len(materials), 32))

    finish(lop, "_tmp", build)


if __name__ == "__main__":
    for n in sys.argv[1:] or SCENES:
        SCENES[n]()
