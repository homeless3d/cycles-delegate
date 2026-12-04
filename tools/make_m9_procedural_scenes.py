#!/usr/bin/env hython
"""Writes the scene.usda of M09_rbd_procedural, M09_ocean_procedural, M09_crowd_procedural, M09_feather_procedural and M09_karma_procedural_file: real LOP networks
(hython; Houdini 22 used for the committed scenes, Houdini 21 for M09_karma_procedural_file). Usage: hython tools/make_m9_procedural_scenes.py [scene ...]

husk runs Houdini procedurals for any delegate before the render (`--allowed-procedurals basic`, its default), so the delegate
only sees the meshes the procedural writes; the scene checks that Cycles gets the same pieces in the same places as Karma.

Two unit boxes, the pieces `piece0` and `piece1` of one mesh prim /World/rbd/tower (primvar `piecename`), rest at x = -2 and
x = 2. The simulation points (one per piece, `piecename` = the mesh path plus the piece name, `P`, `orient`, `pivot`, `scale`: the LOP needs all four) move piece0
up by 1.5 and turn piece1 by 45 degrees about z and move it down by 1.5. The same orthographic view and dome as the M09
instance scenes (12 x 8 units, 16 px per unit)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_m9_instance_scenes import real_scene, write_real_scene  # noqa: E402


def rbd_procedural():
    import hou

    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    pieces = geo.createNode("attribwrangle", "pieces")
    pieces.parm("class").set(0)  # detail: builds both boxes
    pieces.parm("snippet").set('''for (int i = 0; i < 2; i++) {
    float x0 = i == 0 ? -2.5 : 1.5;
    int pts[];
    for (int k = 0; k < 8; k++) append(pts, addpoint(0, set(x0 + k % 2, -0.5 + (k / 2) % 2, -0.5 + k / 4)));
    int faces[] = {0,2,3,1, 4,5,7,6, 0,1,5,4, 2,6,7,3, 0,4,6,2, 1,3,7,5};
    for (int f = 0; f < 6; f++) {
        int pr = addprim(0, "poly", pts[faces[4*f]], pts[faces[4*f+1]], pts[faces[4*f+2]], pts[faces[4*f+3]]);
        setprimattrib(0, "path", pr, "/World/rbd/tower");
        setprimattrib(0, "piecename", pr, sprintf("piece%d", i));
    }
}
''')
    sim = geo.createNode("attribwrangle", "sim_points")
    sim.parm("class").set(0)
    sim.parm("snippet").set('''// one simulation point per piece: P is where the piece's pivot goes, orient its rotation
int a = addpoint(0, set(-2, 1.5, 0));
setpointattrib(0, "orient", a, quaternion(0, {0, 0, 1}));
setpointattrib(0, "pivot", a, set(0, 0, 0));
setpointattrib(0, "scale", a, set(1, 1, 1));
setpointattrib(0, "piecename", a, "/World/rbd/tower/piece0");
setpointattrib(0, "name", a, "piece0");
int b = addpoint(0, set(2, -1.5, 0));
setpointattrib(0, "orient", b, quaternion(radians(45), {0, 0, 1}));
setpointattrib(0, "pivot", b, set(0, 0, 0));
setpointattrib(0, "scale", b, set(1, 1, 1));
setpointattrib(0, "piecename", b, "/World/rbd/tower/piece1");
setpointattrib(0, "name", b, "piece1");
''')
    stage = hou.node("/stage")
    si = stage.createNode("sopimport", "tower")
    si.parm("soppath").set(pieces.path())
    si.parm("pathprefix").set("/World/rbd")
    proc = stage.createNode("houdinirbdprocedural", "rbd")
    proc.setInput(0, si)
    proc.parm("primpath").set("/World/rbd/procedural")
    proc.parm("primpattern").set("/World/rbd/tower")
    proc.parm("pointprimitive").set("/World/rbd_points/points")  # the LOP makes the parent of the points invisible
    proc.parm("points").set(sim.path())
    proc.parm("behavior").set("current")
    proc.parm("motionblur").set(0)
    proc.parm("previewprocedural").set(0)  # the preview bakes the result into the stage and hides the inputs: husk must run it
    try:
        proc.cook(force=True)
    except hou.OperationFailed:
        pass
    for node in (pieces, sim, si, proc):
        assert not node.errors(), (node.path(), node.errors())
    comment = ("# Houdini Procedural: RBD LOP in a real network (tools/make_m9_procedural_scenes.py, Houdini 22): two unit boxes, pieces of one mesh, rest at x = -2 and\n"
               "# x = 2; the simulation points move piece0 up by 1.5 and turn piece1 45 degrees about z and move it down by 1.5. husk runs the procedural for any delegate.\n"
               "# Values measured with Karma 22 are in check.py.\n")
    return real_scene(proc, "M09_rbd_procedural", comment, samples=16, frame=1)


def ocean_procedural():
    """A real Houdini Procedural: Ocean LOP: a 12 x 12 grid in the XZ plane, seen edge on by the orthographic camera, displaced by an
    Ocean Spectrum (64 x 64, wind 5, amplitude scale 15) saved next to the scene; no ocean materials (the default surface)."""
    import hou
    from pxr import Sdf

    name = "M09_ocean_procedural"
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    spec = geo.createNode("oceanspectrum", "spectrum")
    spec.parm("res").set(6)
    spec.parm("gridsize").set(12)
    spec.parm("ampscale").set(15)
    spec.geometry().saveToFile(os.path.join(d, "spectrum.bgeo.sc"))
    grid = geo.createNode("grid", "grid")
    for p, v in (("sizex", 12), ("sizey", 12), ("rows", 49), ("cols", 49)):
        grid.parm(p).set(v)
    proc = hou.node("/stage").createNode("houdinioceanprocedural", "ocean")
    proc.parm("primpath").set("/World/ocean_procedural")
    proc.parm("spectrumfile").set(os.path.join(d, "spectrum.bgeo.sc"))
    proc.parm("rendergeo").set(grid.path())
    for p in ("assignsurface", "assigninterior", "assignproxy", "enableinterior"):
        proc.parm(p).set(0)
    proc.cook(force=True)
    for node in (spec, grid, proc):
        assert not node.errors(), (node.path(), node.errors())
    comment = ("# Houdini Procedural: Ocean LOP in a real network (tools/make_m9_procedural_scenes.py, Houdini 22): a 12 x 12 grid in the XZ plane seen\n"
               "# edge on, displaced by the Ocean Spectrum in spectrum.bgeo.sc. husk runs the procedural for any delegate. Karma 22's silhouette is in check.py.\n")
    stage = real_scene(proc, name, comment, samples=16, frame=1)
    stage.RemovePrim("/World/ocean_procedural/mtl")  # the ocean materials, not assigned
    for prim in stage.Traverse():
        attr = prim.GetAttribute("primvars:define_and_setup_ocean_procedural:spectra")
        if attr:
            attr.Set(Sdf.AssetPath("./spectrum.bgeo.sc"))
    return stage


def crowd_procedural():
    """A real Houdini Procedural: Crowd LOP on a KineFX agent: a 0.4 x 2 x 0.4 box (8 divisions) captured by a three-joint
    skeleton (root, mid at y = 1, tip at y = 2), posed with `mid` turned -90 degrees about z, three agents 3 units apart (Crowd
    Source formation), imported with SOP Import Crowd (instanced SkelRoots)."""
    import hou

    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    skin = geo.createNode("box", "skin")
    for p, v in (("sizex", 0.4), ("sizey", 2), ("sizez", 0.4), ("ty", 1), ("type", 1), ("divrate2", 8)):
        skin.parm(p).set(v)
    skinname = geo.createNode("attribwrangle", "skinname")
    skinname.setInput(0, skin)
    skinname.parm("class").set(1)
    skinname.parm("snippet").set('s@name = "body";')  # the agent shape's name
    skel = geo.createNode("attribwrangle", "skeleton")
    skel.parm("class").set(0)
    skel.parm("snippet").set('''int a = addpoint(0, {0, 0, 0}); int b = addpoint(0, {0, 1, 0}); int c = addpoint(0, {0, 2, 0});
setpointattrib(0, "name", a, "root"); setpointattrib(0, "name", b, "mid"); setpointattrib(0, "name", c, "tip");
matrix3 m = ident(); setpointattrib(0, "transform", a, m); setpointattrib(0, "transform", b, m); setpointattrib(0, "transform", c, m);
addprim(0, "polyline", a, b); addprim(0, "polyline", b, c);
''')
    cap = geo.createNode("kinefx::jointcaptureproximity", "capture")
    cap.setInput(0, skinname)
    cap.setInput(1, skel)
    pose = geo.createNode("attribwrangle", "pose")  # the animated pose: world transforms, mid and tip turned -90 degrees about z
    pose.setInput(0, skel)
    pose.parm("snippet").set('''if (s@name != "root") {
    matrix3 r = ident(); rotate(r, radians(-90), {0, 0, 1}); 3@transform = r;
    if (s@name == "tip") @P = {1, 1, 0};
}
''')
    rig = geo.createNode("kinefx::agentfromrig", "rig")
    rig.setInput(0, skel)
    layer = geo.createNode("agentlayer::2.0", "layer")
    layer.setInput(0, rig)
    layer.setInput(1, cap)
    layer.setInput(2, skel)
    source = geo.createNode("crowdsource::3.0", "source")
    source.setInput(0, layer)
    for p, v in (("layout", 1), ("formationrows", 1), ("formationcols", 3), ("formationspacing", 3)):
        source.parm(p).set(v)
    agent = geo.createNode("kinefx::agentposefromrig", "agent")  # the pose of the placed agents
    agent.setInput(0, source)
    agent.setInput(1, pose)
    agent.setInput(2, skel)
    stage = hou.node("/stage")
    imp = stage.createNode("sopcrowdimport", "crowd")
    imp.parm("soppath").set(agent.path())
    proc = stage.createNode("houdinicrowdprocedural", "proc")
    proc.setInput(0, imp)
    proc.cook(force=True)
    for node in (skin, skel, cap, pose, rig, layer, source, agent, imp, proc):
        assert not node.errors(), (node.path(), node.errors())
    comment = ("# Houdini Procedural: Crowd LOP in a real network (tools/make_m9_procedural_scenes.py, Houdini 22): three KineFX agents (a box captured by a\n"
               "# three-joint skeleton, the middle joint turned -90 degrees about z) 3 units apart, as SOP Import Crowd writes them. husk runs the procedural for\n"
               "# any delegate. Karma 22's coverage is in check.py.\n")
    return real_scene(proc, "M09_crowd_procedural", comment, samples=16, frame=1)


def karma_procedural_file():
    """The Karma Procedural LOP's `file` and `vdbiso` types in a real LOP network, with Houdini 21 (its VDB files are read by
    Karma 21 and 22; Houdini 22 writes a VDB version 21 cannot read). Six points, one procedural each, all with a red
    UsdPreviewSurface bound to the points: row 1 (y = 1.5) `file` of a coarse polygon sphere without N (x = -4, flat), the same
    with point N (x = 0, smooth) and a unit box turned 45 degrees about z by the point's `orient` (x = 4); row 2 (y = -2)
    `vdbiso` of a VDB file of two level sets (a sphere of radius 0.5 at x - 0.6 and a box of 0.8 at y + 0.6: only the first
    is used, x = -4), `file` of the same VDB (both surfaces, x = 0) and `file` of a torus in Wavefront OBJ (x = 4). The files
    are written next to the scene; the paths in the scene are relative to the repository root (tests/run_test.sh renders
    from there; the LOP writes the path it is given and Karma opens it as it is)."""
    import hou
    from pxr import Sdf, UsdShade, Vt

    name = "M09_karma_procedural_file"
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    rel = "tests/scenes/" + name + "/"
    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    sphere = geo.createNode("sphere", "coarse")
    for p, v in (("type", 1), ("rows", 8), ("cols", 10)):
        sphere.parm(p).set(v)
    sphere.geometry().saveToFile(os.path.join(d, "coarse.bgeo.sc"))
    normals = geo.createNode("normal", "normals")
    normals.setInput(0, sphere)
    normals.parm("type").set(0)  # point normals
    normals.geometry().saveToFile(os.path.join(d, "coarse_n.bgeo.sc"))
    box = geo.createNode("box", "box")
    box.geometry().saveToFile(os.path.join(d, "box.bgeo.sc"))
    torus = geo.createNode("torus", "torus")
    torus.parm("type").set(1)
    torus.geometry().saveToFile(os.path.join(d, "torus.obj"))
    small = geo.createNode("sphere", "small")
    for p, v in (("type", 2), ("scale", 0.5), ("tx", -0.6)):
        small.parm(p).set(v)
    first = geo.createNode("vdbfrompolygons", "first")
    first.setInput(0, small)
    first.parm("voxelsize").set(0.1)
    first.parm("distancename").set("a")
    cube = geo.createNode("box", "cube")
    for p, v in (("scale", 0.8), ("ty", 0.6)):
        cube.parm(p).set(v)
    second = geo.createNode("vdbfrompolygons", "second")
    second.setInput(0, cube)
    second.parm("voxelsize").set(0.1)
    second.parm("distancename").set("b")
    grids = geo.createNode("merge", "grids")
    grids.setInput(0, first)
    grids.setInput(1, second)
    grids.geometry().saveToFile(os.path.join(d, "twogrids.vdb"))

    proc = hou.node("/stage").createNode("karmaprocedural", "kp")
    proc.parm("primpath").set("/World/kp")
    sub = proc.node("sopnet/subnet")
    for child in sub.children():
        child.destroy()
    pts = sub.createNode("attribwrangle", "points")
    pts.parm("class").set(0)
    pts.parm("snippet").set('''vector P[] = {{-4, 1.5, 0}, {0, 1.5, 0}, {4, 1.5, 0}, {-4, -2, 0}, {0, -2, 0}, {4, -2, 0}};
foreach (vector p; P) addpoint(0, p);
setpointattrib(0, "orient", 2, quaternion(radians(45), {0, 0, 1}));
''')
    pts.setDisplayFlag(True)
    pts.setRenderFlag(True)
    kinds = (("file", "coarse.bgeo.sc"), ("file", "coarse_n.bgeo.sc"), ("file", "box.bgeo.sc"), ("vdbiso", "twogrids.vdb"),
             ("file", "twogrids.vdb"), ("file", "torus.obj"))
    proc.parm("procedurals").set(len(kinds))
    for i, (kind, f) in enumerate(kinds):
        proc.parm("group%d" % (i + 1)).set(str(i))
        proc.parm("type%d" % (i + 1)).set(1 if kind == "file" else 2)
        proc.parm(("filename%d" if kind == "file" else "vdbfile%d") % (i + 1)).set(rel + f)
    proc.cook(force=True)
    for node in (sphere, normals, grids, pts, proc):
        assert not node.errors(), (node.path(), node.errors())
    comment = ("# Karma Procedural LOP (deprecated, still rendered by Karma 22) of types file and vdbiso in a real network (tools/make_m9_procedural_scenes.py,\n"
               "# Houdini 21; the files are next to this scene and named relative to the repository root). Row 1: a coarse polygon sphere without N\n"
               "# (flat), the same with N (smooth), a unit box turned 45 degrees by the point's orient; row 2: vdbiso of a VDB of two level sets\n"
               "# (the first only), file of the same VDB (both), a torus in OBJ. A red material is bound to the points. Karma 22's values are in check.py.\n")
    stage = real_scene(proc, name, comment, samples=32, intensity=0.2, frame=1)
    world = stage.GetPrimAtPath("/World")
    sun = stage.DefinePrim("/World/sun", "DistantLight")
    sun.CreateAttribute("inputs:intensity", Sdf.ValueTypeNames.Float).Set(15000.0)
    sun.CreateAttribute("inputs:angle", Sdf.ValueTypeNames.Float).Set(1.0)
    sun.CreateAttribute("xformOp:rotateXYZ", Sdf.ValueTypeNames.Double3).Set((0, 45, 0))
    sun.CreateAttribute("xformOpOrder", Sdf.ValueTypeNames.TokenArray).Set(Vt.TokenArray(["xformOp:rotateXYZ"]))
    material = UsdShade.Material.Define(stage, "/World/mtl/red")
    shader = UsdShade.Shader.Define(stage, "/World/mtl/red/surface")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set((0.8, 0.1, 0.1))
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    for prim in stage.Traverse():
        if prim.GetTypeName() == "Points":
            UsdShade.MaterialBindingAPI.Apply(prim).Bind(material)
    settings = stage.GetPrimAtPath("/Render/settings")
    settings.CreateAttribute("karma:global:pathtracedsamples", Sdf.ValueTypeNames.Int).Set(32)
    normal = stage.DefinePrim("/Render/normal", "RenderVar")
    normal.CreateAttribute("dataType", Sdf.ValueTypeNames.Token, variability=Sdf.VariabilityUniform).Set("normal3f")
    normal.CreateAttribute("sourceName", Sdf.ValueTypeNames.String, variability=Sdf.VariabilityUniform).Set("normal")
    normal.CreateAttribute("sourceType", Sdf.ValueTypeNames.Token, variability=Sdf.VariabilityUniform).Set("raw")
    normal.CreateAttribute("driver:parameters:aov:husk:name", Sdf.ValueTypeNames.String).Set("normal")
    stage.GetPrimAtPath("/Render/product").GetRelationship("orderedVars").AddTarget("/Render/normal")
    assert world
    return stage


def feather_procedural():
    """A real Houdini Procedural: Feather LOP. The feather is Houdini's default feather shape (`$HFS/houdini/geo/
    default_feather_curves.bgeo` through Feather Shape Organize and Feather Template from Shape); Feather Template Interpolate puts it
    on three vertical guides 3 units apart (x = -3, 0, 3, y = -3 to 3, `id` 0 to 2, `barborient` the identity). Feather Surface
    makes the rest deformers, Feather Deform (Surfaces, Capture) captures the groom on them, and the animated deformers are the rest
    ones moved up 0.5 and turned 20 degrees about z. The groom and the deformers are hidden, as the Houdini docs set it up; husk
    runs the procedural, which writes the barbs as curves. The groom and deformers are in feather.usdc (2 MB as text)."""
    import hou
    from pxr import Sdf

    name = "M09_feather_procedural"
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", name)
    os.makedirs(d, exist_ok=True)
    for n in hou.node("/obj").children() + hou.node("/stage").children():
        n.destroy()
    geo = hou.node("/obj").createNode("geo", "g")
    shape = geo.createNode("file", "shape")
    shape.parm("file").set("$HFS/houdini/geo/default_feather_curves.bgeo")
    org = geo.createNode("feathershapeorg", "organize")
    org.setInput(0, shape)
    template = geo.createNode("feathertemplatefromshape", "template")
    template.setInput(0, org)
    guides = geo.createNode("attribwrangle", "guides")
    guides.parm("class").set(0)
    guides.parm("snippet").set('''float xs[] = {-3, 0, 3};
foreach (int i; float x; xs) {
    int pts[];
    for (int k = 0; k < 5; k++) append(pts, addpoint(0, set(x, -3 + 1.5 * k, 0)));
    setprimattrib(0, "id", addprim(0, "polyline", pts), i);
    foreach (int p; pts) setpointattrib(0, "barborient", p, vector4({0, 0, 0, 1}));
}
''')
    groom = geo.createNode("feathertemplateinterpolate", "groom")
    groom.setInput(0, guides)
    groom.setInput(3, template)
    groom.parm("lookupmethod").set(0)  # the first template
    rest = geo.createNode("feathersurface", "rest")
    rest.setInput(0, groom)
    capture = geo.createNode("featherdeform", "capture")
    capture.setInput(0, groom)
    capture.setInput(3, rest)
    capture.parm("deformertype").set(2)  # surfaces
    capture.parm("mode").set(1)  # capture
    anim = geo.createNode("xform", "anim")
    anim.setInput(0, rest)
    anim.parm("ty").set(0.5)
    anim.parm("rz").set(20)
    stage = hou.node("/stage")
    last = None
    for sop, path in ((capture, "/World/feather/groom"), (rest, "/World/feather/deformer_rest"), (anim, "/World/feather/deformer_anim")):
        imp = stage.createNode("sopimport")
        if last:
            imp.setInput(0, last)
        imp.parm("soppath").set(sop.path())
        imp.parm("pathprefix").set(path)
        last = imp
    prim = stage.createNode("primitive", "procedural_prim")
    prim.setInput(0, last)
    prim.parm("primpath").set("/World/feather/procedural")
    prim.parm("primtype").set("UsdGeomBasisCurves")
    proc = stage.createNode("houdinifeatherprocedural", "feather")
    proc.setInput(0, prim)
    proc.parm("procprim").set("/World/feather/procedural")
    proc.parm("groomrestprim").set("/World/feather/groom/curve_0")
    proc.parm("deformerrestprim").set("/World/feather/deformer_rest/mesh_0")
    proc.parm("deformeranimprim").set("/World/feather/deformer_anim/mesh_0")
    hide = stage.createNode("configureprimitive", "hide_inputs")
    hide.setInput(0, proc)
    hide.parm("primpattern").set("/World/feather/groom /World/feather/deformer_rest /World/feather/deformer_anim")
    hide.parm("setvisibility").set(1)
    hide.parm("visibility").set("invisible")
    hide.cook(force=True)
    for node in (template, groom, rest, capture, anim, proc, hide):
        assert not node.errors(), (node.path(), node.errors())
    comment = ("# Houdini Procedural: Feather LOP in a real network (tools/make_m9_procedural_scenes.py, Houdini 22): Houdini's default feather on three\n"
               "# vertical guides 3 units apart, captured on its Feather Surface, the animated deformers moved up 0.5 and turned 20 degrees about z.\n"
               "# The groom and the deformers (hidden) are in feather.usdc. husk runs the procedural for any delegate. Karma 22's values are in check.py.\n")
    scene = real_scene(hide, name, comment, samples=16, frame=1)
    root = scene.GetRootLayer()
    heavy = Sdf.Layer.CreateNew(os.path.join(d, "feather.usdc"))
    Sdf.CreatePrimInLayer(heavy, "/World")
    for child in ("groom", "deformer_rest", "deformer_anim"):
        path = Sdf.Path("/World/feather").AppendChild(child)
        Sdf.CreatePrimInLayer(heavy, path)
        Sdf.CopySpec(root, path, heavy, path)
        del root.GetPrimAtPath("/World/feather").nameChildren[child]
    heavy.GetPrimAtPath("/World").specifier = Sdf.SpecifierOver
    heavy.GetPrimAtPath("/World/feather").specifier = Sdf.SpecifierOver
    heavy.Save()
    root.subLayerPaths.append("./feather.usdc")
    return scene


if __name__ == "__main__":
    which = sys.argv[1:] or ["M09_rbd_procedural", "M09_ocean_procedural", "M09_crowd_procedural"]
    if "M09_feather_procedural" in which:
        write_real_scene(feather_procedural(), "M09_feather_procedural")
    if "M09_karma_procedural_file" in which:
        write_real_scene(karma_procedural_file(), "M09_karma_procedural_file")
    if "M09_rbd_procedural" in which:
        write_real_scene(rbd_procedural(), "M09_rbd_procedural")
    if "M09_ocean_procedural" in which:
        write_real_scene(ocean_procedural(), "M09_ocean_procedural")
    if "M09_crowd_procedural" in which:
        write_real_scene(crowd_procedural(), "M09_crowd_procedural")
