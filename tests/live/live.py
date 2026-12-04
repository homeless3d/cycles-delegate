# hython script run by tests/run_live.sh. Every scenario builds a stage, renders it through the
# delegate, edits it and checks the pixels again. A crash stops the whole run: the last "==" line
# names the scenario that died.
import ctypes
import math
import time
import os
import sys
import traceback

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, UsdUtils, UsdVol, Vt

lib = ctypes.CDLL(sys.argv[1])
lib.bench_create.restype = ctypes.c_void_p
lib.bench_create.argtypes = [ctypes.c_long, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, ctypes.c_double]
lib.bench_render.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double]
lib.bench_tick.argtypes = [ctypes.c_void_p, ctypes.c_double]
lib.bench_converged.argtypes = [ctypes.c_void_p]
lib.bench_resize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
lib.bench_pixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_float)]
lib.bench_setting.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
lib.bench_get_setting.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
lib.bench_get_setting.restype = ctypes.c_double
lib.bench_new_pass.argtypes = [ctypes.c_void_p]
lib.bench_aov.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
lib.bench_aov_pixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
lib.bench_aov_pixel.restype = ctypes.c_float
lib.bench_destroy.argtypes = [ctypes.c_void_p]

PLUGIN = os.environ.get("RENDERER", "HdHouCyclesPlugin").encode()
SIZE = 64
UNIT = SIZE / 8.0  # the camera shows x, y in -4..4
NAN = float("nan")


def stage(metersPerUnit=1.0):
    s = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageMetersPerUnit(s, metersPerUnit)
    UsdGeom.SetStageUpAxis(s, "Y")
    cam = UsdGeom.Camera.Define(s, "/cam")
    cam.CreateProjectionAttr("orthographic")
    cam.CreateHorizontalApertureAttr(80)
    cam.CreateVerticalApertureAttr(80)
    cam.AddTranslateOp().Set(Gf.Vec3d(0, 0, 10))
    return s


def quad(s, path="/m", cx=0.0, cy=0.0, half=1.0):
    m = UsdGeom.Mesh.Define(s, path)
    m.CreatePointsAttr([(cx - half, cy - half, 0), (cx + half, cy - half, 0),
                        (cx + half, cy + half, 0), (cx - half, cy + half, 0)])
    m.CreateFaceVertexCountsAttr([4])
    m.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    m.CreateSubdivisionSchemeAttr("none")
    return m


def diffuse(s, path, color):
    mat = UsdShade.Material.Define(s, path)
    shader = UsdShade.Shader.Define(s, path + "/surf")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
    shader.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.0)
    mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return mat


class Bench:
    def __init__(self, s, metersPerUnit=1.0, samples=4):
        self.id = UsdUtils.StageCache.Get().Insert(s)
        self.stage = s
        self.size = (SIZE, SIZE)
        self.h = lib.bench_create(self.id.ToLongInt(), PLUGIN, b"/cam", SIZE, SIZE, samples, metersPerUnit)
        assert self.h, "bench_create failed"

    def render(self, time=NAN):
        # The limit only ends a render that hangs. At nice 19 on a busy machine the first render of camera_drag, 15 s on a quiet one, passed 30 s
        assert lib.bench_render(self.h, time, 120.0) == 1, "render did not converge"

    def tick(self, time=NAN):
        lib.bench_tick(self.h, time)

    def converged(self):
        return bool(lib.bench_converged(self.h))

    def resize(self, w, h):
        self.size = (w, h)
        lib.bench_resize(self.h, w, h)

    def setting(self, name, value):
        lib.bench_setting(self.h, name.encode(), value)

    def new_pass(self):
        lib.bench_new_pass(self.h)

    def aov(self, name):
        lib.bench_aov(self.h, name.encode())

    def aov_px(self, x, y):
        return lib.bench_aov_pixel(self.h, int(self.size[0] / 2 + x * self.size[0] / 8),
                                   int(self.size[1] / 2 + y * self.size[1] / 8))

    def px(self, x, y):
        """Pixel at world (x, y). Hydra's buffers run bottom-up."""
        ix = int(self.size[0] / 2 + x * self.size[0] / 8)
        iy = int(self.size[1] / 2 + y * self.size[1] / 8)
        out = (ctypes.c_float * 4)()
        lib.bench_pixel(self.h, ix, iy, out)
        return tuple(out)

    def covered(self, x, y):
        return self.px(x, y)[3] > 0.5

    def close(self):
        lib.bench_destroy(self.h)
        self.h = None
        UsdUtils.StageCache.Get().Erase(self.id)


SCENARIOS = {}


def scenario(f):
    SCENARIOS[f.__name__] = f
    return f


def ds(colour=(1, 1, 1), light=0.5):
    """Colour of a prim without a material facing a uniform light `light` (the grey default world is 0.5): Karma's default surface,
    0.4 x displayColor (white without one) plus a gloss of 0.037 (M03_default_surface)."""
    return tuple((0.4 * c + 0.037) * light for c in colour)


def near(got, want, tol=0.04):
    assert all(abs(g - w) <= tol for g, w in zip(got, want)), f"got {got}, expected {want}"


@scenario
def points_edit():
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    assert b.covered(0, 0) and not b.covered(3, 0)
    m.GetPointsAttr().Set([(2, -1, 0), (3.5, -1, 0), (3.5, 1, 0), (2, 1, 0)])
    b.render()
    assert b.covered(3, 0) and not b.covered(0, 0), "the mesh did not move"
    b.close()


@scenario
def topology_change():
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    # one quad -> two quads with more points
    m.GetPointsAttr().Set([(-3, -1, 0), (-1, -1, 0), (-1, 1, 0), (-3, 1, 0),
                           (1, -1, 0), (3, -1, 0), (3, 1, 0), (1, 1, 0)])
    m.GetFaceVertexCountsAttr().Set([4, 4])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 3, 4, 5, 6, 7])
    b.render()
    assert b.covered(-2, 0) and b.covered(2, 0) and not b.covered(0, 0), "new topology not rendered"
    # and back down to a triangle
    m.GetPointsAttr().Set([(-1, -1, 0), (1, -1, 0), (0, 1, 0)])
    m.GetFaceVertexCountsAttr().Set([3])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2])
    b.render()
    assert b.covered(0, 0) and not b.covered(-2, 0) and not b.covered(2, 0)
    b.close()


@scenario
def topology_with_uvs_and_normals():
    """Face-varying primvars must follow the topology, whatever order the edits come in."""
    s = stage()
    m = quad(s)
    st = UsdGeom.PrimvarsAPI(m).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying)
    st.Set([(0, 0), (1, 0), (1, 1), (0, 1)])
    nrm = UsdGeom.PrimvarsAPI(m).CreatePrimvar("normals", Sdf.ValueTypeNames.Normal3fArray, UsdGeom.Tokens.faceVarying)
    nrm.Set([(0, 0, 1)] * 4)
    b = Bench(s)
    b.render()
    m.GetPointsAttr().Set([(-1, -1, 0), (1, -1, 0), (0, 1, 0)])
    m.GetFaceVertexCountsAttr().Set([3])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2])
    b.render()  # primvars are stale here: must not crash
    st.Set([(0, 0), (1, 0), (1, 1)])
    nrm.Set([(0, 0, 1)] * 3)
    b.render()
    assert b.covered(0, 0)
    b.close()


@scenario
def empty_mesh():
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    m.GetPointsAttr().Set(Vt.Vec3fArray())
    m.GetFaceVertexCountsAttr().Set(Vt.IntArray())
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray())
    b.render()
    assert not b.covered(0, 0), "emptied mesh still drawn"
    quad(s)
    b.render()
    assert b.covered(0, 0), "mesh did not come back"
    b.close()


@scenario
def too_few_points():
    """A topology that indexes more points than there are must render nothing, not crash."""
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 7])
    b.render()
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 3])
    b.render()
    assert b.covered(0, 0)
    m.GetSubdivisionSchemeAttr().Set("catmullClark")
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 7])
    b.render()
    m.GetSubdivisionSchemeAttr().Set("loop")
    b.render()
    b.close()


@scenario
def subdivision_switch():
    s = stage()
    m = quad(s, half=2)
    b = Bench(s)
    b.render()
    assert b.covered(1.8, 1.8)
    m.GetSubdivisionSchemeAttr().Set("catmullClark")
    b.render()
    m.GetSubdivisionSchemeAttr().Set("loop")
    b.render()
    m.GetSubdivisionSchemeAttr().Set("none")
    b.render()
    assert b.covered(1.8, 1.8), "back to no subdivision"
    b.close()


@scenario
def visibility():
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    assert b.covered(0, 0)
    m.MakeInvisible()
    b.render()
    assert not b.covered(0, 0), "invisible mesh drawn"
    m.MakeVisible()
    b.render()
    assert b.covered(0, 0), "visible again"
    b.close()


@scenario
def transform_edit():
    s = stage()
    m = quad(s)
    op = m.AddTranslateOp()
    b = Bench(s)
    b.render()
    op.Set(Gf.Vec3d(2.5, 0, 0))
    b.render()
    assert b.covered(2.5, 0) and not b.covered(0, 0), "transform not applied"
    b.close()


@scenario
def add_remove_every_prim_type():
    s = stage()
    b = Bench(s)
    b.render()
    for define in (lambda: quad(s, "/x"),
                   lambda: UsdGeom.Sphere.Define(s, "/x"),
                   lambda: UsdGeom.Cube.Define(s, "/x"),
                   lambda: UsdGeom.Cone.Define(s, "/x"),
                   lambda: UsdGeom.Cylinder.Define(s, "/x"),
                   lambda: UsdGeom.Capsule.Define(s, "/x")):
        define()
        b.render()
        assert b.covered(0, 0), "added prim not drawn"
        s.RemovePrim("/x")
        b.render()
        assert not b.covered(0, 0), "removed prim still drawn"
    c = UsdGeom.BasisCurves.Define(s, "/c")
    c.CreateTypeAttr("linear")
    c.CreateCurveVertexCountsAttr([2])
    c.CreatePointsAttr([(-3, 0, 0), (3, 0, 0)])
    c.CreateWidthsAttr([1.0])
    c.SetWidthsInterpolation("constant")
    b.render()
    assert b.covered(0, 0), "curve not drawn"
    s.RemovePrim("/c")
    b.render()
    assert not b.covered(0, 0)
    p = UsdGeom.Points.Define(s, "/p")
    p.CreatePointsAttr([(0, 0, 0)])
    p.CreateWidthsAttr([2.0])
    p.SetWidthsInterpolation("constant")
    b.render()
    assert b.covered(0, 0), "point not drawn"
    s.RemovePrim("/p")
    b.render()
    assert not b.covered(0, 0)
    b.close()


@scenario
def curves_points_bad_sizes():
    s = stage()
    c = UsdGeom.BasisCurves.Define(s, "/c")
    c.CreateTypeAttr("linear")
    c.CreateCurveVertexCountsAttr([2, 2])
    c.CreatePointsAttr([(-3, 1, 0), (3, 1, 0), (-3, -1, 0), (3, -1, 0)])
    c.CreateWidthsAttr([0.5])
    c.SetWidthsInterpolation("constant")
    p = UsdGeom.Points.Define(s, "/p")
    p.CreatePointsAttr([(0, 3, 0), (1, 3, 0), (2, 3, 0)])
    p.CreateWidthsAttr([0.5])
    p.SetWidthsInterpolation("constant")
    b = Bench(s)
    b.render()
    assert b.covered(0, 1)
    # fewer widths and colours than vertices
    c.GetWidthsAttr().Set([0.5, 0.5])
    c.SetWidthsInterpolation("vertex")
    UsdGeom.PrimvarsAPI(c).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set([(1, 0, 0)])
    p.GetWidthsAttr().Set([0.5])
    p.SetWidthsInterpolation("vertex")
    UsdGeom.PrimvarsAPI(p).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set([(1, 0, 0)])
    b.render()
    # vertex counts asking for more points than exist
    c.GetCurveVertexCountsAttr().Set([2, 9])
    b.render()
    # points emptied
    p.GetPointsAttr().Set(Vt.Vec3fArray())
    c.GetPointsAttr().Set(Vt.Vec3fArray())
    b.render()
    assert not b.covered(0, 1)
    b.close()


@scenario
def material_rebind_and_edit():
    s = stage()
    m = quad(s)
    red = diffuse(s, "/red", (1, 0, 0))
    green = diffuse(s, "/green", (0, 1, 0))
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], ds())
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(red)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    UsdShade.MaterialBindingAPI(m.GetPrim()).Bind(green)
    b.render()
    near(b.px(0, 0)[:3], (0, 0.5, 0))
    UsdShade.Shader(s.GetPrimAtPath("/green/surf")).GetInput("diffuseColor").Set(Gf.Vec3f(0, 0, 1))
    b.render()
    near(b.px(0, 0)[:3], (0, 0, 0.5))
    UsdShade.MaterialBindingAPI(m.GetPrim()).UnbindAllBindings()
    b.render()
    near(b.px(0, 0)[:3], ds())
    b.close()


@scenario
def primvar_reader_connect():
    """A primvar is copied into Cycles only while a shader reads it: connecting a primvar reader
    in a live edit must build the mesh again with it, and disconnecting it must not leave a stale colour."""
    s = stage()
    m = quad(s)
    UsdGeom.PrimvarsAPI(m).CreatePrimvar("tint", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
        [Gf.Vec3f(1, 0, 0)] * 4)
    mat = diffuse(s, "/mat", (0, 0, 1))
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0, 0, 0.5))
    reader = UsdShade.Shader.Define(s, "/mat/tint")
    reader.CreateIdAttr("UsdPrimvarReader_float3")
    reader.CreateInput("varname", Sdf.ValueTypeNames.String).Set("tint")
    reader.CreateOutput("result", Sdf.ValueTypeNames.Float3)
    UsdShade.Shader(s.GetPrimAtPath("/mat/surf")).GetInput("diffuseColor").ConnectToSource(reader.ConnectableAPI(), "result")
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    UsdShade.Shader(s.GetPrimAtPath("/mat/surf")).GetInput("diffuseColor").DisconnectSource()
    b.render()
    near(b.px(0, 0)[:3], (0, 0, 0.5))
    b.close()


@scenario
def osl_shader_edit():
    os.environ["CYCLES_SHADING_SYSTEM"] = "osl"  # read when the delegate starts
    s = stage()
    m = quad(s)
    material = UsdShade.Material.Define(s, "/osl")
    shader = UsdShade.Shader.Define(s, "/osl/surf")
    shader.SetSourceCode("shader e(color c = 0, output closure color E = 0)\n{\n    E = c * emission();\n}\n", "osl")
    shader.CreateInput("c", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.2, 0.4, 0.6))
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(material)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0.2, 0.4, 0.6))
    shader.GetInput("c").Set(Gf.Vec3f(0.7, 0.1, 0.3))  # a parameter
    b.render()
    near(b.px(0, 0)[:3], (0.7, 0.1, 0.3))
    shader.SetSourceCode("shader e(color c = 0, output closure color E = 0)\n{\n    E = c * 0.5 * emission();\n}\n", "osl")  # the code
    b.render()
    near(b.px(0, 0)[:3], (0.35, 0.05, 0.15))
    shader.SetSourceCode("this is not OSL", "osl")  # a mistake while editing gives the default surface, not a crash
    b.render()
    assert b.px(0, 0)[3] > 0.5
    b.close()
    del os.environ["CYCLES_SHADING_SYSTEM"]


@scenario
def curve_ends_and_points_resized():
    # The round ends of linear curves are point clouds: a change of size must not leave the clouds after it with stale offsets
    s = stage()
    def curve(path, y, count):
        c = UsdGeom.BasisCurves.Define(s, path)
        c.CreateTypeAttr("linear")
        c.CreateCurveVertexCountsAttr([count])
        c.CreatePointsAttr([(-3 + 6 * i / (count - 1), y, 0) for i in range(count)])
        c.CreateWidthsAttr([0.5])
        c.SetWidthsInterpolation("constant")
        return c
    first = curve("/first", 2, 6)
    curve("/second", 0, 3)
    p = UsdGeom.Points.Define(s, "/p")
    p.CreatePointsAttr([(-2, -2, 0), (0, -2, 0), (2, -2, 0)])
    p.CreateWidthsAttr([0.8])
    p.SetWidthsInterpolation("constant")
    q = UsdGeom.Points.Define(s, "/q")
    q.CreatePointsAttr([(-2, 3, 0), (2, 3, 0)])
    q.CreateWidthsAttr([0.5])
    q.SetWidthsInterpolation("constant")
    # its colours are per point, so a wrong offset shows
    UsdGeom.PrimvarsAPI(q).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set([(0, 1, 0), (1, 0, 0)])
    b = Bench(s)
    b.render()
    for x, y in [(0, 2), (0, 0), (2, -2), (2, 3)]:
        assert b.covered(x, y), f"({x}, {y}) not drawn"
    def colours_kept(when):
        left, right = b.px(-2, 3), b.px(2, 3)
        assert left[1] > 5 * left[0] and right[0] > 5 * right[1], f"{when}: the points' colours moved: {left}, {right}"
    colours_kept("at first")
    # the first curve loses keys, then the first points prim loses points
    first.GetCurveVertexCountsAttr().Set([2])
    first.GetPointsAttr().Set([(-3, 2, 0), (3, 2, 0)])
    b.render()
    for x, y in [(0, 2), (0, 0), (2, -2), (2, 3)]:
        assert b.covered(x, y), f"after the curve: ({x}, {y}) not drawn"
    colours_kept("after the curve")
    p.GetPointsAttr().Set([(0, -2, 0), (2, -2, 0)])
    b.render()
    assert not b.covered(-2, -2), "removed point still drawn"
    colours_kept("after the points")
    for x, y in [(0, 2), (0, 0), (2, -2), (2, 3)]:
        assert b.covered(x, y), f"after the points: ({x}, {y}) not drawn"
    s.RemovePrim("/first")
    b.render()
    assert not b.covered(0, 2), "removed curve still drawn"
    for x, y in [(0, 0), (2, -2), (2, 3)]:
        assert b.covered(x, y), f"after the removal: ({x}, {y}) not drawn"
    b.close()


@scenario
def material_removed_while_bound():
    s = stage()
    m = quad(s)
    c = UsdGeom.BasisCurves.Define(s, "/c")
    c.CreateTypeAttr("linear")
    c.CreateCurveVertexCountsAttr([2])
    c.CreatePointsAttr([(-3, 3, 0), (3, 3, 0)])
    c.CreateWidthsAttr([0.5])
    c.SetWidthsInterpolation("constant")
    p = UsdGeom.Points.Define(s, "/p")
    p.CreatePointsAttr([(0, -3, 0)])
    p.CreateWidthsAttr([1.0])
    p.SetWidthsInterpolation("constant")
    red = diffuse(s, "/red", (1, 0, 0))
    for prim in (m, c, p):
        UsdShade.MaterialBindingAPI.Apply(prim.GetPrim()).Bind(red)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    s.RemovePrim("/red")
    b.render()
    near(b.px(0, 0)[:3], ds())
    near(b.px(0, 3)[:3], ds(), 0.1)
    near(b.px(0, -3)[:3], ds(), 0.1)
    # and back again under the same path
    diffuse(s, "/red", (0, 1, 0))
    b.render()
    near(b.px(0, 0)[:3], (0, 0.5, 0))
    b.close()


@scenario
def subset_material_removed():
    s = stage()
    m = quad(s)
    m.GetPointsAttr().Set([(-2, -1, 0), (0, -1, 0), (0, 1, 0), (-2, 1, 0),
                           (0, -1, 0), (2, -1, 0), (2, 1, 0), (0, 1, 0)])
    m.GetFaceVertexCountsAttr().Set([4, 4])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 3, 4, 5, 6, 7])
    subset = UsdGeom.Subset.Define(s, "/m/right")
    subset.CreateElementTypeAttr("face")
    subset.CreateFamilyNameAttr("materialBind")
    subset.CreateIndicesAttr([1])
    red = diffuse(s, "/red", (1, 0, 0))
    UsdShade.MaterialBindingAPI.Apply(subset.GetPrim()).Bind(red)
    b = Bench(s)
    b.render()
    near(b.px(1, 0)[:3], (0.5, 0, 0))
    s.RemovePrim("/red")
    b.render()
    near(b.px(1, 0)[:3], ds())
    b.close()


@scenario
def lights_add_remove():
    s = stage()
    quad(s, half=3.5)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], ds())  # default world
    light = UsdLux.DistantLight.Define(s, "/sun")
    light.CreateIntensityAttr(1.0)
    b.render()
    ambient_gone = b.px(0, 0)[0]
    assert 0.0 < ambient_gone < 0.9 * ds()[0], f"sun replaces the default world: {ambient_gone}"
    light.CreateIntensityAttr(2.0)
    b.render()
    assert abs(b.px(0, 0)[0] / ambient_gone - 2) < 0.1, "intensity edit ignored"
    s.RemovePrim("/sun")
    b.render()
    near(b.px(0, 0)[:3], ds())  # world back
    for kind in (UsdLux.SphereLight, UsdLux.RectLight, UsdLux.DiskLight, UsdLux.CylinderLight):
        l = kind.Define(s, "/l")
        l.AddTranslateOp().Set(Gf.Vec3d(0, 0, 3))
        b.render()
        s.RemovePrim("/l")
        b.render()
    near(b.px(0, 0)[:3], ds())
    b.close()


@scenario
def dome_add_remove():
    s = stage()
    quad(s, half=3.5)
    b = Bench(s)
    b.render()
    dome = UsdLux.DomeLight.Define(s, "/dome")
    dome.CreateIntensityAttr(2.0)
    b.render()
    near(b.px(0, 0)[:3], ds(light=2.0), 0.1)
    # second dome, then remove the one in use
    dome2 = UsdLux.DomeLight.Define(s, "/dome2")
    dome2.CreateIntensityAttr(1.0)
    b.render()
    s.RemovePrim("/dome")
    b.render()
    near(b.px(0, 0)[:3], ds(light=1.0), 0.1)
    s.RemovePrim("/dome2")
    b.render()
    near(b.px(0, 0)[:3], ds())
    b.close()


@scenario
def light_visibility():
    s = stage()
    quad(s, half=3.5)
    l = UsdLux.DistantLight.Define(s, "/sun")
    b = Bench(s)
    b.render()
    lit = b.px(0, 0)[0]
    assert lit > 0.01
    UsdGeom.Imageable(l).MakeInvisible()
    b.render()
    assert b.px(0, 0)[0] < 0.1 * lit, f"invisible light still lights: {b.px(0, 0)[0]} vs {lit}"
    UsdGeom.Imageable(l).MakeVisible()
    b.render()
    assert abs(b.px(0, 0)[0] - lit) < 0.2 * lit, "light did not come back"
    b.close()


def instancer(s, positions, path="/inst"):
    inst = UsdGeom.PointInstancer.Define(s, path)
    cube = UsdGeom.Cube.Define(s, path + "/proto/cube")
    cube.CreateSizeAttr(1.0)
    inst.CreatePrototypesRel().SetTargets([Sdf.Path(path + "/proto")])
    inst.CreatePositionsAttr(positions)
    inst.CreateProtoIndicesAttr([0] * len(positions))
    return inst


@scenario
def instancer_counts():
    s = stage()
    inst = instancer(s, [(-2, 0, 0), (0, 0, 0), (2, 0, 0)])
    b = Bench(s)
    b.render()
    assert b.covered(-2, 0) and b.covered(0, 0) and b.covered(2, 0), "three instances"
    inst.GetPositionsAttr().Set(Vt.Vec3fArray())
    inst.GetProtoIndicesAttr().Set(Vt.IntArray())
    b.render()
    assert not b.covered(0, 0), "zero instances"
    positions = [(-3, 0, 0), (-1.5, 0, 0), (0, 0, 0), (1.5, 0, 0), (3, 0, 0)]
    inst.GetPositionsAttr().Set(positions)
    inst.GetProtoIndicesAttr().Set([0] * 5)
    b.render()
    assert all(b.covered(x, 0) for x, _, _ in positions), "five instances"
    # scales authored, then removed again
    inst.CreateScalesAttr([(0.2, 0.2, 0.2)] * 5)
    b.render()
    assert not b.covered(0.4, 0), "scales ignored"
    inst.GetScalesAttr().Block()
    b.render()
    assert b.covered(0.4, 0), "removed scales still apply"
    s.RemovePrim("/inst")
    b.render()
    assert not b.covered(0, 0), "instancer removed"
    b.close()


@scenario
def camera_edit():
    s = stage()
    quad(s, cx=2)
    b = Bench(s)
    b.render()
    assert b.covered(2, 0) and not b.covered(0, 0)
    cam = UsdGeom.Camera(s.GetPrimAtPath("/cam"))
    cam.GetPrim().GetAttribute("xformOp:translate").Set(Gf.Vec3d(2, 0, 10))
    b.render()
    assert b.covered(0, 0) and not b.covered(2, 0), "camera move ignored"
    b.close()


@scenario
def progressive_refine_restart():
    """What the Solaris viewport asks of the delegate: executes the pass over and over; the image gets cleaner every few samples, a camera
    move starts it over (noisy again), it converges and then stays converged and idle (the viewport stops asking)."""
    s = stage()
    quad(s, half=3)
    light = UsdLux.SphereLight.Define(s, "/lamp")
    light.CreateRadiusAttr(0.3)
    light.CreateIntensityAttr(60.0)
    light.AddTranslateOp().Set(Gf.Vec3d(0, 0, 1.5))
    cam = UsdGeom.Xformable(s.GetPrimAtPath("/cam")).GetOrderedXformOps()[0]
    b = Bench(s, samples=256)
    b.resize(96, 96)

    def block():
        """Luminance of a 12 x 12 block of the lit quad."""
        return [b.px(-1.5 + 3 * i / 11, -1.5 + 3 * j / 11)[0] for i in range(12) for j in range(12)]

    def error(vals, reference):
        """RMS distance to the converged block, relative to its mean: the noise left in `vals`."""
        mean = sum(reference) / len(reference)
        return (sum((v - r) ** 2 for v, r in zip(vals, reference)) / len(vals)) ** 0.5 / mean

    def run_until_converged(limit=30.0):
        first = None
        t0 = time.time()
        while time.time() - t0 < limit:
            b.tick()
            if first is None and b.px(0, 0)[3] > 0.5:
                first = block()
            if first is not None and b.converged():
                return first
            time.sleep(0.005)
        raise AssertionError("did not converge")

    first = run_until_converged()
    final = block()
    # the first image that shows is noisy (far from the converged one) and the next ticks only cleaned it
    noise = error(first, final)
    assert noise > 0.03, f"the first image was already converged (noise {noise:.3f}): nothing refined"
    assert b.converged()
    # converged = idle: Hydra clients stop and the CPU is free
    c0, w0 = time.process_time(), time.time()
    for _ in range(40):
        b.tick()
        time.sleep(0.025)
        assert b.converged(), "a converged pass woke up by itself"
    cores = (time.process_time() - c0) / (time.time() - w0)
    assert cores < 0.4, f"{cores:.2f} cores busy while converged"
    # a camera move restarts: not converged straight away, noisy again, the image moved, and it converges again
    before = b.px(2.5, 0)[3]
    cam.Set(Gf.Vec3d(2, 0, 10))
    b.tick()
    assert not b.converged(), "camera move did not restart the render"
    again = run_until_converged()
    again_final = block()
    assert error(again, again_final) > 0.03, "a restart should start noisy again"
    assert before > 0.5 and b.px(2.5, 0)[3] < 0.5, "the image did not follow the camera"
    assert b.converged()
    b.close()
    print(f"first image noise {noise:.3f}, after the restart {error(again, again_final):.3f}, idle {cores:.2f} cores")


@scenario
def edits_while_rendering():
    s = stage()
    m = quad(s, half=3)
    b = Bench(s, samples=4096)
    b.tick()
    for i in range(60):
        m.GetPointsAttr().Set([(-1 - i % 3, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)])
        b.tick()
    m.GetFaceVertexCountsAttr().Set([3])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2])
    b.tick()
    for i in range(10):
        l = UsdLux.DistantLight.Define(s, "/sun")
        b.tick()
        s.RemovePrim("/sun")
        b.tick()
    b.close()


@scenario
def resize_while_rendering():
    s = stage()
    quad(s, half=3)
    b = Bench(s, samples=4096)
    b.tick()
    for size in (128, 32, 256, 16, 64):
        for _ in range(5):
            b.tick()
        b.resize(size, size)
    b.close()
    s = stage()
    quad(s, half=3)
    b = Bench(s)
    b.render()
    b.resize(128, 128)
    b.render()
    assert b.covered(2.5, 2.5) and not b.covered(3.5, 3.5), "wrong framing after resize"
    b.close()


@scenario
def replaced_render_pass():
    """Clients create the new pass before dropping the old one: the session must survive."""
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    b.new_pass()
    m.GetPointsAttr().Set([(2, -1, 0), (3.5, -1, 0), (3.5, 1, 0), (2, 1, 0)])
    b.render()
    assert b.covered(3, 0), "render stopped with the old pass"
    b.close()


@scenario
def units_change():
    s = stage()
    quad(s, half=2)
    l = UsdLux.SphereLight.Define(s, "/l")
    l.AddTranslateOp().Set(Gf.Vec3d(0, 0, 3))
    b = Bench(s)
    b.render()
    assert b.covered(1.5, 0)
    lit = b.px(0, 0)[0]
    # geometry, light and camera all scale together: the same image
    b.setting("stageMetersPerUnit", 0.01)
    b.render()
    assert b.covered(1.5, 0) and not b.covered(3, 0), "objects and camera disagree after the unit change"
    assert abs(b.px(0, 0)[0] - lit) < 0.25 * lit, f"light not rescaled: {b.px(0, 0)[0]} vs {lit}"
    b.close()


@scenario
def shutter_change():
    s = stage()
    m = quad(s, half=1)
    op = m.AddTranslateOp()
    op.Set(Gf.Vec3d(-2, 0, 0), 0)
    op.Set(Gf.Vec3d(2, 0, 0), 2)
    b = Bench(s, samples=64)
    b.render(1.0)
    near(b.px(0, 0), ds() + (1.0,))  # no shutter: sharp at the frame
    b.setting("shutter:open", -1.0)
    b.setting("shutter:close", 1.0)
    b.render(1.0)
    a = b.px(0, 0)[3]
    assert 0.2 < a < 0.8, f"motion blur not picked up: alpha {a}"
    b.setting("disableMotionBlur", 1.0)
    b.render(1.0)
    near(b.px(0, 0)[3:], (1.0,))
    b.setting("disableMotionBlur", 0.0)
    b.setting("instantaneousShutter", 1.0)  # husk always sends 0 for it, whatever the stage says: only a client can set it
    b.render(1.0)
    near(b.px(0, 0)[3:], (1.0,))
    b.close()


@scenario
def shutter_change_selective():
    """A change of the shutter re-samples only the prims whose transform or points vary in time; a change of
    units still re-syncs all of them (they have the unit baked in)."""
    s = stage()
    quad(s, "/still", cx=-2.5, half=0.5)
    quad(s, "/still2", cx=-2.5, cy=2.5, half=0.5)
    slider = quad(s, "/slides", cx=2.5, half=0.5)
    op = slider.AddTranslateOp()
    op.Set(Gf.Vec3d(0, 0, 0), 0)
    op.Set(Gf.Vec3d(0, 1, 0), 2)
    morph = quad(s, "/deforms", cx=2.5, cy=-2.5, half=0.5)
    pts = morph.GetPointsAttr()
    base = list(pts.Get())
    pts.Set(base, 0)
    pts.Set([(x + 1, y, z) for x, y, z in base], 2)
    b = Bench(s, samples=32)
    resyncs = lambda: int(lib.bench_get_setting(b.h, b"cycles:stats:motion_resyncs"))
    b.render(1.0)
    before = resyncs()
    b.setting("shutter:open", -1.0)
    b.setting("shutter:close", 1.0)
    b.render(1.0)
    assert resyncs() - before == 2, f"{resyncs() - before} prims re-synced, the two animated ones expected"
    assert 0.1 < b.px(2.5, 0.0)[3] < 0.9 or 0.1 < b.px(2.5, 0.5)[3] < 0.9, "the sliding quad is not blurred after the change"
    before = resyncs()
    b.setting("shutter:close", 0.5)
    b.render(1.0)
    assert resyncs() - before == 2, "a second change of the shutter re-synced something else"
    before = resyncs()
    b.setting("stageMetersPerUnit", 0.01)
    b.render(1.0)
    assert resyncs() - before == 4, f"{resyncs() - before} prims re-synced after a change of units, all four expected"
    b.close()


@scenario
def camera_drag():
    """The camera moves on every frame, faster than a first sample takes at this size (a viewport drag). A reset on every frame cancels
    the render before it delivers anything, and the image would freeze until the camera stops: it must keep following instead."""
    s = stage()
    m = quad(s, half=1)
    glass = UsdShade.Material.Define(s, "/glass")
    shader = UsdShade.Shader.Define(s, "/glass/surf")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(0.2)
    shader.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.4)
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.1)
    glass.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    for j in range(16):  # something to chew on: a first sample of the whole image takes longer than a frame
        for i in range(16):
            sphere = UsdGeom.Sphere.Define(s, f"/s{i}_{j}")
            sphere.CreateRadiusAttr(0.3)
            sphere.AddTranslateOp().Set(Gf.Vec3d(-3.75 + i * 0.5, -3.75 + j * 0.5, -1))
            UsdShade.MaterialBindingAPI.Apply(sphere.GetPrim()).Bind(glass)
    dome = UsdLux.DomeLight.Define(s, "/dome")
    dome.CreateIntensityAttr(1.0)
    cam = UsdGeom.Xformable(s.GetPrimAtPath("/cam")).GetOrderedXformOps()[0]
    b = Bench(s, samples=16)
    b.resize(1024, 1024)
    b.render()

    def quad_centre():
        row = [b.px(-4 + 8 * i / 200, 0)[3] for i in range(200)]
        # the quad is opaque, in front of everything, and the spheres have gaps: its edges are the long run
        best, start, run = (0, 0), 0, 0
        for i, a in enumerate(row):
            run = run + 1 if a > 0.9 else 0
            if run > best[0]:
                best = (run, i - run + 1)
        return -4 + 8 * (best[1] + best[0] / 2) / 200

    start = quad_centre()
    assert abs(start) < 0.2, f"quad at {start}"
    frames = 180
    seen = []
    t0 = time.time()
    for f in range(frames):
        x = 2.0 * math.sin(f / frames * 2 * math.pi)
        cam.Set(Gf.Vec3d(x, 0, 10))
        b.tick()
        time.sleep(1 / 60)
        seen.append((round(quad_centre(), 2), x))
    elapsed = time.time() - t0
    updates = sum(1 for a, c in zip(seen, seen[1:]) if a[0] != c[0])
    # the image follows: it changes often, and it stays close to where the camera really is (the quad moves against the camera)
    lag = sorted(abs(c[0] + c[1]) for c in seen)
    print(f"{frames} camera moves in {elapsed:.1f} s: {updates} image changes, median error {lag[len(lag) // 2]:.2f} units, largest {lag[-1]:.2f}")
    assert updates >= 8, f"only {updates} image changes in {frames} camera moves: the image does not follow the camera"
    assert lag[len(lag) // 2] < 1.0, f"the image lags the camera by {lag[len(lag) // 2]:.2f} units"
    # and the render still reaches the final image when the camera stops
    b.render()
    assert abs(quad_centre() + seen[-1][1]) < 0.15
    b.close()


@scenario
def shutter_from_camera():
    """A client that sends no shutter settings (husk does, a Hydra client may not): the render camera's shutter:open and close apply, for an
    object that moves under a static camera, also when the prims have synced before the camera is known, and edits of the camera follow."""
    s = stage()
    m = quad(s, half=1)
    op = m.AddTranslateOp()
    op.Set(Gf.Vec3d(-2, 0, 0), 0)
    op.Set(Gf.Vec3d(2, 0, 0), 2)
    cam = UsdGeom.Camera(s.GetPrimAtPath("/cam"))
    cam.CreateShutterOpenAttr(-1.0)
    cam.CreateShutterCloseAttr(1.0)
    b = Bench(s, samples=64)
    b.render(1.0)
    a = b.px(0, 0)[3]
    assert 0.2 < a < 0.8, f"object not blurred with the camera's shutter: alpha {a}"
    # closing the camera's shutter makes it sharp
    cam.GetShutterOpenAttr().Set(0.0)
    cam.GetShutterCloseAttr().Set(0.0)
    b.render(1.0)
    near(b.px(0, 0)[3:], (1.0,))
    # the settings win as soon as they are sent
    b.setting("shutter:open", -1.0)
    b.setting("shutter:close", 1.0)
    b.render(1.0)
    a = b.px(0, 0)[3]
    assert 0.2 < a < 0.8, f"object not blurred with the shutter settings: alpha {a}"
    b.close()


@scenario
def purpose_change():
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    assert b.covered(0, 0)
    m.CreatePurposeAttr("proxy")
    b.render()
    assert not b.covered(0, 0), "proxy purpose drawn"
    m.GetPurposeAttr().Set("render")
    b.render()
    assert b.covered(0, 0), "render purpose hidden"
    b.close()


@scenario
def display_color_edit():
    s = stage()
    m = quad(s)
    pv = UsdGeom.PrimvarsAPI(m).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.constant)
    pv.Set([(1, 0, 0)])
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], ds((1, 0, 0)))
    pv.Set([(0, 1, 0)])
    b.render()
    near(b.px(0, 0)[:3], ds((0, 1, 0)))
    pv.SetInterpolation(UsdGeom.Tokens.vertex)
    pv.Set([(0, 0, 1)] * 4)
    b.render()
    near(b.px(0, 0)[:3], ds((0, 0, 1)))
    pv.Set([(0, 0, 1)])  # too few values for the interpolation
    b.render()
    pv.GetAttr().Clear()
    pv.GetAttr().GetPrim().RemoveProperty(pv.GetAttr().GetName())
    b.render()
    near(b.px(0, 0)[:3], ds())
    b.close()


@scenario
def subset_edit():
    s = stage()
    m = quad(s)
    m.GetPointsAttr().Set([(-2, -1, 0), (0, -1, 0), (0, 1, 0), (-2, 1, 0),
                           (0, -1, 0), (2, -1, 0), (2, 1, 0), (0, 1, 0)])
    m.GetFaceVertexCountsAttr().Set([4, 4])
    m.GetFaceVertexIndicesAttr().Set([0, 1, 2, 3, 4, 5, 6, 7])
    red = diffuse(s, "/red", (1, 0, 0))
    subset = UsdGeom.Subset.Define(s, "/m/one")
    subset.CreateElementTypeAttr("face")
    subset.CreateFamilyNameAttr("materialBind")
    subset.CreateIndicesAttr([1])
    UsdShade.MaterialBindingAPI.Apply(subset.GetPrim()).Bind(red)
    b = Bench(s)
    b.render()
    near(b.px(1, 0)[:3], (0.5, 0, 0))
    near(b.px(-1, 0)[:3], ds())
    subset.GetIndicesAttr().Set([0])
    b.render()
    near(b.px(-1, 0)[:3], (0.5, 0, 0))
    near(b.px(1, 0)[:3], ds())
    s.RemovePrim("/m/one")
    b.render()
    near(b.px(-1, 0)[:3], ds())
    b.close()


@scenario
def primvar_read_by_material():
    """Editing and removing a primvar a material reads; added after the first render."""
    s = stage()
    m = quad(s)
    mat = UsdShade.Material.Define(s, "/mat")
    surf = UsdShade.Shader.Define(s, "/mat/surf")
    surf.CreateIdAttr("UsdPreviewSurface")
    surf.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
    surf.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.0)
    read = UsdShade.Shader.Define(s, "/mat/read")
    read.CreateIdAttr("UsdPrimvarReader_float3")
    read.CreateInput("varname", Sdf.ValueTypeNames.String).Set("tint")
    out = read.CreateOutput("result", Sdf.ValueTypeNames.Float3)
    surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(out)
    mat.CreateSurfaceOutput().ConnectToSource(surf.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0, 0, 0))
    pv = UsdGeom.PrimvarsAPI(m).CreatePrimvar("tint", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.constant)
    pv.Set([(1, 0, 0)])
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    pv.SetInterpolation(UsdGeom.Tokens.vertex)
    pv.Set([(0, 1, 0)] * 4)
    b.render()
    near(b.px(0, 0)[:3], (0, 0.5, 0))
    m.GetPrim().RemoveProperty("primvars:tint")
    b.render()
    near(b.px(0, 0)[:3], (0, 0, 0))
    b.close()


@scenario
def instance_primvar_edit():
    """Per-instance primvars of a PointInstancer edited live: displayColor, a float a material reads (added after the first
    render, edited, removed), a too short array, and a per-instance render visibility."""
    s = stage()
    inst = UsdGeom.PointInstancer.Define(s, "/inst")
    quad(s, "/inst/proto/quad", half=1.0)
    inst.CreatePrototypesRel().SetTargets([Sdf.Path("/inst/proto")])
    inst.CreatePositionsAttr([(-2, 0, 0), (2, 0, 0)])
    inst.CreateProtoIndicesAttr([0, 0])
    mat = UsdShade.Material.Define(s, "/mat")
    surf = UsdShade.Shader.Define(s, "/mat/surf")
    surf.CreateIdAttr("UsdPreviewSurface")
    surf.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
    surf.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.0)
    read = UsdShade.Shader.Define(s, "/mat/read")
    read.CreateIdAttr("UsdPrimvarReader_float")
    read.CreateInput("varname", Sdf.ValueTypeNames.String).Set("myval")
    surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(read.CreateOutput("result", Sdf.ValueTypeNames.Float))
    mat.CreateSurfaceOutput().ConnectToSource(surf.ConnectableAPI(), "surface")
    b = Bench(s, samples=64)  # the gloss of the default surface is noisy at 4 samples (one instance read 0.16 for 0.22)
    api = UsdGeom.PrimvarsAPI(inst)

    # displayColor: a colour per instance, edited, then removed
    b.render()
    near(b.px(-2, 0)[:3], ds())
    color = api.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex)
    color.Set([(1, 0, 0), (0, 1, 0)])
    b.render()
    near(b.px(-2, 0)[:3], ds((1, 0, 0)))
    near(b.px(2, 0)[:3], ds((0, 1, 0)))
    color.Set([(0, 0, 1), (1, 1, 0)])
    b.render()
    near(b.px(-2, 0)[:3], ds((0, 0, 1)))
    near(b.px(2, 0)[:3], ds((1, 1, 0)))
    color.Set([(0, 0, 1)])  # too short: the second instance falls back
    b.render()
    near(b.px(-2, 0)[:3], ds((0, 0, 1)))
    inst.GetPrim().RemoveProperty("primvars:displayColor")
    b.render()
    near(b.px(-2, 0)[:3], ds())
    near(b.px(2, 0)[:3], ds())

    # a float a material reads, added after the first render
    UsdShade.MaterialBindingAPI.Apply(s.GetPrimAtPath("/inst/proto/quad")).Bind(mat)
    b.render()
    near(b.px(-2, 0)[:3], (0, 0, 0))
    val = api.CreatePrimvar("myval", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.vertex)
    val.Set([0.2, 0.8])
    b.render()
    near(b.px(-2, 0)[:3], (0.1, 0.1, 0.1))
    near(b.px(2, 0)[:3], (0.4, 0.4, 0.4))
    val.Set([0.8, 0.2])
    b.render()
    near(b.px(-2, 0)[:3], (0.4, 0.4, 0.4))
    near(b.px(2, 0)[:3], (0.1, 0.1, 0.1))
    # one more instance than values
    inst.GetPositionsAttr().Set([(-2, 0, 0), (2, 0, 0), (0, 3, 0)])
    inst.GetProtoIndicesAttr().Set([0, 0, 0])
    b.render()
    near(b.px(-2, 0)[:3], (0.4, 0.4, 0.4))
    assert b.covered(0, 3), "the third instance is missing"
    inst.GetPositionsAttr().Set([(-2, 0, 0), (2, 0, 0)])
    inst.GetProtoIndicesAttr().Set([0, 0])
    inst.GetPrim().RemoveProperty("primvars:myval")
    b.render()
    near(b.px(-2, 0)[:3], (0, 0, 0))

    # a render visibility for one instance
    vis = api.CreatePrimvar("karma:object:rendervisibility", Sdf.ValueTypeNames.StringArray, UsdGeom.Tokens.vertex)
    vis.Set(["-primary", "*"])
    b.render()
    assert not b.covered(-2, 0) and b.covered(2, 0), "the first instance should be hidden from the camera"
    vis.Set(["*", "-primary"])
    b.render()
    assert b.covered(-2, 0) and not b.covered(2, 0), "the second instance should be hidden from the camera"
    inst.GetPrim().RemoveProperty("primvars:karma:object:rendervisibility")
    b.render()
    assert b.covered(-2, 0) and b.covered(2, 0), "removed visibility still applies"
    b.close()


@scenario
def geomcolor_edit():
    """A material with ND_geomcolor_color3: white until the prim has a displayColor, then the colour, again white when it is removed. Same for an
    instance's displayColor, whose prototype then has neither."""
    s = stage()
    m = quad(s, "/m", cx=-2)
    inst = UsdGeom.PointInstancer.Define(s, "/inst")
    quad(s, "/inst/proto/quad")
    inst.CreatePrototypesRel().SetTargets([Sdf.Path("/inst/proto")])
    inst.CreatePositionsAttr([(2, 0, 0)])
    inst.CreateProtoIndicesAttr([0])
    mat = UsdShade.Material.Define(s, "/mat")
    surf = UsdShade.Shader.Define(s, "/mat/surf")
    surf.CreateIdAttr("ND_standard_surface_surfaceshader")
    surf.CreateInput("specular", Sdf.ValueTypeNames.Float).Set(0.0)
    color = UsdShade.Shader.Define(s, "/mat/color")
    color.CreateIdAttr("ND_geomcolor_color3")
    surf.CreateInput("base_color", Sdf.ValueTypeNames.Color3f).ConnectToSource(color.CreateOutput("out", Sdf.ValueTypeNames.Color3f))
    mat.CreateOutput("mtlx:surface", Sdf.ValueTypeNames.Token).ConnectToSource(surf.CreateOutput("out", Sdf.ValueTypeNames.Token))
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    UsdShade.MaterialBindingAPI.Apply(s.GetPrimAtPath("/inst/proto/quad")).Bind(mat)
    b = Bench(s)
    b.render()
    near(b.px(-2, 0)[:3], (0.5, 0.5, 0.5))
    near(b.px(2, 0)[:3], (0.5, 0.5, 0.5))

    own = UsdGeom.PrimvarsAPI(m).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.constant)
    own.Set([(1, 0, 0)])
    each = UsdGeom.PrimvarsAPI(inst).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex)
    each.Set([(0, 1, 0)])
    b.render()
    near(b.px(-2, 0)[:3], (0.5, 0, 0))
    near(b.px(2, 0)[:3], (0, 0.5, 0))

    own.SetInterpolation(UsdGeom.Tokens.vertex)
    own.Set([(0, 0, 1)] * 4)
    each.Set([(1, 1, 0)])
    b.render()
    near(b.px(-2, 0)[:3], (0, 0, 0.5))
    near(b.px(2, 0)[:3], (0.5, 0.5, 0))

    m.GetPrim().RemoveProperty("primvars:displayColor")
    inst.GetPrim().RemoveProperty("primvars:displayColor")
    b.render()
    near(b.px(-2, 0)[:3], (0.5, 0.5, 0.5))
    near(b.px(2, 0)[:3], (0.5, 0.5, 0.5))
    b.close()


def solid_png(path, color):
    """8x8 solid-colour PNG written with OpenImageIO (hython has it)."""
    import OpenImageIO as oiio
    buf = oiio.ImageBuf(oiio.ImageSpec(8, 8, 3, oiio.UINT8))
    oiio.ImageBufAlgo.fill(buf, color)
    assert buf.write(path), buf.geterror()


@scenario
def material_texture_edit():
    """Edits a material during a session: the path of its texture (a new image is loaded), the scale and bias
    of the texture node, and the opacity threshold of the surface."""
    import tempfile
    folder = tempfile.mkdtemp(prefix="m4live")
    red, green = folder + "/red.png", folder + "/green.png"
    solid_png(red, (1, 0, 0))
    solid_png(green, (0, 1, 0))
    s = stage()
    m = quad(s)
    mat = UsdShade.Material.Define(s, "/mat")
    surf = UsdShade.Shader.Define(s, "/mat/surf")
    surf.CreateIdAttr("UsdPreviewSurface")
    surf.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
    surf.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.0)
    tex = UsdShade.Shader.Define(s, "/mat/tex")
    tex.CreateIdAttr("UsdUVTexture")
    path = tex.CreateInput("file", Sdf.ValueTypeNames.Asset)
    path.Set(Sdf.AssetPath(red))
    tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("raw")
    rgb = tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
    a = tex.CreateOutput("r", Sdf.ValueTypeNames.Float)
    surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rgb)
    mat.CreateSurfaceOutput().ConnectToSource(surf.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    path.Set(Sdf.AssetPath(green))  # a new texture is loaded during the session
    b.render()
    near(b.px(0, 0)[:3], (0, 0.5, 0))
    scale = tex.CreateInput("scale", Sdf.ValueTypeNames.Float4)
    scale.Set(Gf.Vec4f(0.5, 0.5, 0.5, 1))
    tex.CreateInput("bias", Sdf.ValueTypeNames.Float4).Set(Gf.Vec4f(0.2, 0, 0, 0))
    b.render()
    near(b.px(0, 0)[:3], (0.1, 0.25, 0))
    # opacity edits: a fraction, then a cutout through the threshold
    opacity = surf.CreateInput("opacity", Sdf.ValueTypeNames.Float)
    opacity.Set(0.5)
    b.render()
    assert 0.35 < b.px(0, 0)[3] < 0.65, b.px(0, 0)
    surf.CreateInput("opacityThreshold", Sdf.ValueTypeNames.Float).Set(0.6)
    b.render()
    assert b.px(0, 0)[3] < 0.05, b.px(0, 0)
    opacity.Set(0.7)
    b.render()
    assert b.px(0, 0)[3] > 0.95, b.px(0, 0)
    b.close()


@scenario
def displacement_edit():
    """A displacement terminal appears, changes and goes while the session runs; the mesh is re-diced each time
    (the plane faces the camera, so its colour stays the same)."""
    s = stage()
    m = quad(s)
    mat = diffuse(s, "/mat", (1, 0, 0))
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    b = Bench(s)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    disp = UsdShade.Shader.Define(s, "/mat/disp")
    disp.CreateIdAttr("ND_displacement_float")
    disp.CreateInput("displacement", Sdf.ValueTypeNames.Float).Set(0.0)
    scale = disp.CreateInput("scale", Sdf.ValueTypeNames.Float)
    scale.Set(1.0)
    out = disp.CreateOutput("out", Sdf.ValueTypeNames.Token)
    mat.CreateDisplacementOutput().ConnectToSource(out)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    disp.GetInput("displacement").Set(0.2)
    UsdGeom.PrimvarsAPI(m).CreatePrimvar("cycles:object:dicing_rate", Sdf.ValueTypeNames.Float,
                                         UsdGeom.Tokens.constant).Set(0.5)
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    UsdGeom.PrimvarsAPI(m).CreatePrimvar("cycles:object:displacement_method", Sdf.ValueTypeNames.String,
                                         UsdGeom.Tokens.constant).Set("bump")
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    mat.GetPrim().RemoveProperty("outputs:displacement")
    s.RemovePrim("/mat/disp")
    b.render()
    near(b.px(0, 0)[:3], (0.5, 0, 0))
    b.close()


@scenario
def tube_light_edit():
    s = stage()
    quad(s, half=3.5)
    l = UsdLux.CylinderLight.Define(s, "/l")
    l.CreateLengthAttr(4)
    l.CreateRadiusAttr(0.2)
    l.CreateIntensityAttr(20)
    l.AddTranslateOp().Set(Gf.Vec3d(0, 0, 3))
    b = Bench(s, samples=256)
    b.render()
    lit = b.px(0, 0)[0]
    assert lit > 0.1, f"tube gives no light: {lit}"
    l.GetIntensityAttr().Set(40)
    b.render()
    assert abs(b.px(0, 0)[0] / lit - 2) < 0.5, "intensity edit ignored"
    UsdLux.ShapingAPI.Apply(l.GetPrim()).CreateShapingConeAngleAttr(20)  # falls back to a Cycles light
    b.render()
    l.GetPrim().RemoveProperty("inputs:shaping:cone:angle")
    b.render()
    assert b.px(0, 0)[0] > lit, "tube did not come back"
    UsdGeom.Imageable(l).MakeInvisible()
    b.render()
    assert b.px(0, 0)[0] < 0.1 * lit, "invisible tube still lights"
    s.RemovePrim("/l")
    b.render()
    b.close()


@scenario
def prim_id_aov():
    s = stage()
    quad(s, "/a", cx=-2)
    quad(s, "/b", cx=2)
    inst = instancer(s, [(-1, 3, 0), (1, 3, 0)])
    b = Bench(s)
    b.aov("primId")
    b.render()
    a, c = b.aov_px(-2, 0), b.aov_px(2, 0)
    assert a >= 0 and c >= 0 and a != c, f"prims must have their own ids: {a}, {c}"
    assert b.aov_px(0, -3) == -1, f"background must be -1: {b.aov_px(0, -3)}"
    i, j = b.aov_px(-1, 3), b.aov_px(1, 3)
    assert i == j and i >= 0 and i not in (a, c), f"instances share their prototype's id: {i}, {j}"
    b.close()


@scenario
def depth_aov():
    """Stage units along the camera axis and 0 on the background, as Karma on the same stage."""
    s = stage(0.01)
    quad(s, "/near", cx=-2)
    far = quad(s, "/far", cx=2)
    far.AddTranslateOp().Set(Gf.Vec3d(0, 0, -5))
    b = Bench(s, metersPerUnit=0.01)
    b.aov("depth")
    b.render()
    assert abs(b.aov_px(-2, 0) - 10) < 0.01, f"near quad: {b.aov_px(-2, 0)}"
    assert abs(b.aov_px(2, 0) - 15) < 0.01, f"far quad: {b.aov_px(2, 0)}"
    assert b.aov_px(0, 3) == 0, f"background: {b.aov_px(0, 3)}"
    b.close()


@scenario
def volume_edit():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scenes")
    vdb = os.path.abspath(os.path.join(root, "M05_vdb_density", "box.vdb"))
    s = stage()
    glow = UsdLux.DomeLight.Define(s, "/dome")
    backdrop = quad(s, "/backdrop", half=3.9)
    backdrop.AddTranslateOp().Set(Gf.Vec3d(0, 0, -3))
    vol = UsdVol.Volume.Define(s, "/vol")
    asset = UsdVol.OpenVDBAsset.Define(s, "/vol/density")
    asset.CreateFilePathAttr(vdb)
    asset.CreateFieldNameAttr("density")
    vol.CreateFieldRelationship("density", asset.GetPath())
    b = Bench(s, samples=32)
    b.render()
    smoke = b.px(0, 0)[0]
    clear = b.px(3, 3)[0]
    assert smoke < 0.9 * clear, f"volume not drawn: {smoke} against {clear}"
    # a material that gains a volume terminal after the prim was bound to it
    mat = UsdShade.Material.Define(s, "/mat")
    surf = UsdShade.Shader.Define(s, "/mat/surf")
    surf.CreateIdAttr("UsdPreviewSurface")
    mat.CreateSurfaceOutput().ConnectToSource(surf.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(vol.GetPrim()).Bind(mat)
    b.render()
    near((b.px(0, 0)[0],), (smoke,), 0.15)  # no volume terminal: the default smoke stays
    shader = UsdShade.Shader.Define(s, "/mat/vol")
    shader.CreateIdAttr("kma_volume")
    shader.CreateInput("absorption", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0, 0, 0))
    mat.CreateVolumeOutput().ConnectToSource(shader.CreateOutput("volume", Sdf.ValueTypeNames.Token))
    b.render()
    assert b.px(0, 0)[0] > 0.9 * clear, f"zero absorption must clear the volume: {b.px(0, 0)[0]} against {clear}"
    s.RemovePrim("/vol")
    b.render()
    near((b.px(0, 0)[0],), (clear,), 0.1)
    b.close()


@scenario
def houdini_field_session():
    """A volume from a SOP Create that was never saved: the field's file path is an op: path into this Houdini session."""
    import hou
    lop = hou.node("/stage").createNode("sopcreate")
    sops = lop.node("sopnet/create")

    def volume(name, value):
        v = sops.createNode("volume")
        v.parm("name").set(name)
        v.parm("initialval1").set(value)
        for axis in "xyz":
            v.parm("size" + axis).set(4)
            v.parm("divs" + axis).set(8)
        v.parm("uniformsamples").set(0)
        return v

    merge = sops.createNode("merge")
    merge.setNextInput(volume("density", 3.0))
    merge.setNextInput(volume("temperature", 0.0))
    out = sops.createNode("output")
    out.setInput(0, merge)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    lop.cook(force=True)
    fields = {p.GetAttribute("fieldName").Get(): p for p in lop.stage().Traverse() if p.GetTypeName() == "HoudiniFieldAsset"}
    path = fields["density"].GetAttribute("filePath").Get().path
    assert path.startswith("op:"), path

    s = stage()
    UsdLux.DomeLight.Define(s, "/dome")
    backdrop = quad(s, "/backdrop", half=3.9)
    backdrop.AddTranslateOp().Set(Gf.Vec3d(0, 0, -3))
    vol = UsdVol.Volume.Define(s, "/vol")
    asset = s.DefinePrim("/vol/density", "HoudiniFieldAsset")
    asset.CreateAttribute("filePath", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(path))
    asset.CreateAttribute("fieldName", Sdf.ValueTypeNames.Token).Set("density")
    asset.CreateAttribute("fieldIndex", Sdf.ValueTypeNames.Int).Set(fields["density"].GetAttribute("fieldIndex").Get())
    vol.CreateFieldRelationship("density", asset.GetPath())
    b = Bench(s, samples=32)
    b.render()
    smoke = b.px(0, 0)[0]
    clear = b.px(3, 3)[0]
    assert smoke < 0.5 * clear, f"the session's volume is not drawn: {smoke} against {clear}"
    # the empty field of the same cook, by name and number
    other = s.DefinePrim("/vol/temperature", "HoudiniFieldAsset")
    other.CreateAttribute("filePath", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(path))
    other.CreateAttribute("fieldName", Sdf.ValueTypeNames.Token).Set("temperature")
    other.CreateAttribute("fieldIndex", Sdf.ValueTypeNames.Int).Set(fields["temperature"].GetAttribute("fieldIndex").Get())
    vol.GetPrim().GetRelationship("field:density").SetTargets([other.GetPath()])
    b.render()
    assert b.px(0, 0)[0] > 0.9 * clear, f"density 0 must clear the volume: {b.px(0, 0)[0]} against {clear}"
    b.close()
    lop.destroy()


@scenario
def houdini_field_sequence():
    """A file path sampled per frame, how a simulation cache arrives: the volume follows the frame."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scenes", "M05_houdini_formats")
    s = stage()
    UsdLux.DomeLight.Define(s, "/dome")
    backdrop = quad(s, "/backdrop", half=3.9)
    backdrop.AddTranslateOp().Set(Gf.Vec3d(0, 0, -3))
    # a white backdrop, brighter than the smoke (the default surface would be about as bright)
    UsdShade.MaterialBindingAPI.Apply(backdrop.GetPrim()).Bind(diffuse(s, "/white", (1, 1, 1)))
    vol = UsdVol.Volume.Define(s, "/vol")
    xf = vol.AddScaleOp()
    xf.Set(Gf.Vec3f(4, 4, 4))
    asset = s.DefinePrim("/vol/density", "HoudiniFieldAsset")
    path = asset.CreateAttribute("filePath", Sdf.ValueTypeNames.Asset)
    path.Set(Sdf.AssetPath(os.path.join(root, "vols.bgeo.sc")), 1)
    path.Set(Sdf.AssetPath(os.path.join(root, "unnamed.bgeo.sc")), 2)
    asset.CreateAttribute("fieldName", Sdf.ValueTypeNames.Token).Set("density")
    index = asset.CreateAttribute("fieldIndex", Sdf.ValueTypeNames.Int)
    index.Set(0, 1)
    vol.CreateFieldRelationship("density", asset.GetPath())
    b = Bench(s, samples=32)
    b.render(1)
    one = b.px(0, 0)[0]  # density 1 (default smoke: lit, so only the order is analytic)
    clear = b.px(3, 3)[0]
    b.render(2)
    two = b.px(0, 0)[0]  # density 0.75
    b.render(1)
    back = b.px(0, 0)[0]
    assert two > one + 0.02 and abs(back - one) < 0.02, f"frame 1 {one}, frame 2 {two}, frame 1 again {back} (clear {clear})"
    b.close()


@scenario
def native_instancing():
    """USD instanceable prims: edits to the shared prototype and to the instances' transforms."""
    s = stage()
    proto = quad(s, "/source/m", half=0.5)
    s.GetPrimAtPath("/source").SetSpecifier(Sdf.SpecifierClass)
    prims = []
    for name, x in (("a", -2), ("b", 0), ("c", 2)):
        xf = UsdGeom.Xform.Define(s, "/" + name)
        xf.AddTranslateOp().Set(Gf.Vec3d(x, 1, 0))
        xf.GetPrim().GetInherits().AddInherit("/source")
        xf.GetPrim().SetInstanceable(True)
        prims.append(xf)
    b = Bench(s)
    b.render()
    assert all(b.covered(x, 1) for x in (-2, 0, 2)), "instances missing"
    assert not b.covered(1, 1) and not b.covered(0, -1)
    prims[1].GetPrim().GetAttribute("xformOp:translate").Set(Gf.Vec3d(0, -2, 0))
    b.render()
    assert b.covered(0, -2) and not b.covered(0, 1), "instance transform ignored"
    proto.GetPointsAttr().Set([(-1, -0.5, 0), (1, -0.5, 0), (1, 0.5, 0), (-1, 0.5, 0)])
    b.render()
    assert b.covered(-2.8, 1), "prototype edit ignored"
    prims[1].GetPrim().SetActive(False)
    b.render()
    assert not b.covered(0, -2), "deactivated instance still drawn"
    b.close()


@scenario
def setting_reads_back():
    """A client must read back what it set, also before the render restarts with it."""
    s = stage()
    quad(s)
    b = Bench(s)
    assert lib.bench_get_setting(b.h, b"samples") == 4
    b.render()
    b.setting("samples", 9.0)
    got = lib.bench_get_setting(b.h, b"samples")
    assert got == 9, f"samples reads back as {got}"
    b.render()
    assert lib.bench_get_setting(b.h, b"samples") == 9
    b.close()


def object_primvar(prim, name, type_name, value):
    """A constant primvar of the Geometry settings (`cycles:object:*` or the Karma alias), authored or edited."""
    pv = UsdGeom.PrimvarsAPI(prim).CreatePrimvar(name, type_name, UsdGeom.Tokens.constant)
    pv.Set(value)
    return pv


@scenario
def holdout_edit():
    """Holdout Mode on and off while rendering: a matte, a shadow catcher (its passes are created and dropped), Karma's alias."""
    s = stage()
    ground = quad(s, "/ground", half=3.0)
    box = quad(s, "/box", half=0.5)
    box.AddTranslateOp().Set(Gf.Vec3d(0, 0, 1))
    b = Bench(s)
    b.render()
    assert b.covered(2, 0) and b.covered(0, 0)
    mode = object_primvar(ground.GetPrim(), "cycles:object:holdout_mode", Sdf.ValueTypeNames.String, "matte")
    b.render()
    assert not b.covered(2, 0), "the matte ground is still in the image"
    assert b.covered(0, 0), "the box in front of the matte vanished"
    mode.Set("shadow_catcher")
    b.render()
    assert not b.covered(2, 0), "the shadow catcher ground is still in the image"
    assert b.covered(0, 0), "the box in front of the catcher vanished"
    mode.Set("none")
    b.render()
    assert b.covered(2, 0), "the ground did not come back"
    mode.Set("shadow_catcher")  # the auxiliary passes again, after they were gone
    b.render()
    assert not b.covered(2, 0)
    ground.GetPrim().RemoveProperty("primvars:cycles:object:holdout_mode")
    b.render()
    assert b.covered(2, 0), "removing the attribute leaves the ground held out"
    object_primvar(ground.GetPrim(), "karma:object:holdoutmode", Sdf.ValueTypeNames.Int, 2)  # Karma's alias
    b.render()
    assert not b.covered(2, 0), "Karma's holdoutmode is not read"
    b.close()


@scenario
def object_mblur_edit():
    """Per-object motion blur edited while rendering: Enable Motion Blur off and on (Cycles name, Karma's alias), the sample counts. Only the
    edited object changes; the control row keeps blurring. Rows: /a control, /b slides (transform), /c deforms (points)."""
    s = stage()
    a = quad(s, "/a", half=0.5, cy=2.5)
    b = quad(s, "/b", half=0.5)
    c = quad(s, "/c", half=0.5, cy=-2.5)
    for m in (a, b):
        op = m.AddTranslateOp()
        op.Set(Gf.Vec3d(-2, 0, 0), 0)
        op.Set(Gf.Vec3d(2, 0, 0), 2)
    pts = c.GetPointsAttr()
    base = list(pts.Get())
    pts.Set([(x - 2, y, z) for x, y, z in base], 0)
    pts.Set([(x + 2, y, z) for x, y, z in base], 2)
    bench = Bench(s, samples=64)
    bench.setting("shutter:open", -1.0)
    bench.setting("shutter:close", 1.0)
    blurred = lambda y: 0.1 < bench.px(0, y)[3] < 0.5 and bench.px(1.5, y)[3] > 0.1  # a quarter of the shutter at the centre
    sharp = lambda y: bench.px(0, y)[3] > 0.9 and bench.px(1.5, y)[3] < 0.05
    bench.render(1.0)
    assert blurred(2.5) and blurred(0) and blurred(-2.5), "the rows do not blur before any edit"
    switch = {}
    for prim in (b, c):
        switch[prim] = object_primvar(prim.GetPrim(), "cycles:object:mblur", Sdf.ValueTypeNames.Bool, False)
    bench.render(1.0)
    assert blurred(2.5), "the control row stopped blurring"
    assert sharp(0), "the transform still blurs with Enable Motion Blur off"
    assert sharp(-2.5), "the points still blur with Enable Motion Blur off"
    for prim in (b, c):
        switch[prim].Set(True)
    bench.render(1.0)
    assert blurred(2.5) and blurred(0) and blurred(-2.5), "Enable Motion Blur on did not bring the blur back"
    for prim in (b, c):
        prim.GetPrim().RemoveProperty("primvars:cycles:object:mblur")
        object_primvar(prim.GetPrim(), "karma:object:mblur", Sdf.ValueTypeNames.Int, 0)  # Karma's alias
    bench.render(1.0)
    assert sharp(0) and sharp(-2.5) and blurred(2.5), "Karma's mblur is not read"
    for prim in (b, c):
        prim.GetPrim().RemoveProperty("primvars:karma:object:mblur")
    bench.render(1.0)
    assert blurred(0) and blurred(-2.5), "removing the attribute leaves the blur off"
    # one sample, not from the stage: the object at the frame
    object_primvar(b.GetPrim(), "cycles:object:samples_from_stage", Sdf.ValueTypeNames.Bool, False)
    object_primvar(b.GetPrim(), "cycles:object:xform_samples", Sdf.ValueTypeNames.Int, 1)
    object_primvar(c.GetPrim(), "cycles:object:samples_from_stage", Sdf.ValueTypeNames.Bool, False)
    object_primvar(c.GetPrim(), "cycles:object:geo_samples", Sdf.ValueTypeNames.Int, 1)
    bench.render(1.0)
    assert sharp(0) and sharp(-2.5) and blurred(2.5), "one sample did not stop the blur"
    # a count of 3 samples, the object sweeps again
    b.GetPrim().GetAttribute("primvars:cycles:object:xform_samples").Set(3)
    c.GetPrim().GetAttribute("primvars:cycles:object:geo_samples").Set(3)
    bench.render(1.0)
    assert blurred(0) and blurred(-2.5), "three samples do not blur"
    bench.close()

    # The same on a point instancer: its own switch and Instance Motion Samples decide, the prototype's do not
    s = stage()
    inst = instancer(s, [(-2, 2.5, 0)])
    inst.GetPositionsAttr().Set([(-2, 2.5, 0)], 0)
    inst.GetPositionsAttr().Set([(2, 2.5, 0)], 2)
    cube = UsdGeom.Cube.Get(s, "/inst/proto/cube")
    cube.GetSizeAttr().Set(0.99)
    bench = Bench(s, samples=64)
    bench.setting("shutter:open", -1.0)
    bench.setting("shutter:close", 1.0)
    bench.render(1.0)
    assert blurred(2.5), "the instance does not blur"
    proto = object_primvar(cube.GetPrim(), "cycles:object:mblur", Sdf.ValueTypeNames.Bool, False)
    bench.render(1.0)
    assert blurred(2.5), "the prototype's switch stopped the blur of its instances"
    switch = object_primvar(inst.GetPrim(), "cycles:object:mblur", Sdf.ValueTypeNames.Bool, False)
    bench.render(1.0)
    assert sharp(2.5), "the instancer's switch off did not stop the blur"
    switch.Set(True)
    bench.render(1.0)
    assert blurred(2.5), "the instancer's switch on did not bring the blur back"
    samples = object_primvar(inst.GetPrim(), "cycles:object:instance_samples", Sdf.ValueTypeNames.Int, 1)
    bench.render(1.0)
    assert sharp(2.5), "one instance sample did not stop the blur"
    samples.Set(2)
    bench.render(1.0)
    assert blurred(2.5), "two instance samples do not blur"
    bench.close()


@scenario
def visibility_edit():
    """Render visibility edited while rendering: the camera ray bit, an empty expression, the Karma alias."""
    s = stage()
    m = quad(s)
    b = Bench(s)
    b.render()
    assert b.covered(0, 0)
    vis = object_primvar(m.GetPrim(), "cycles:object:rendervisibility", Sdf.ValueTypeNames.String, "-primary")
    b.render()
    assert not b.covered(0, 0), "hidden from the camera but drawn"
    vis.Set("primary|shadow")
    b.render()
    assert b.covered(0, 0), "visible to the camera again"
    vis.Set("")
    b.render()
    assert not b.covered(0, 0), "an empty expression means no ray sees the object"
    vis.Set("*")
    b.render()
    assert b.covered(0, 0)
    m.GetPrim().RemoveProperty("primvars:cycles:object:rendervisibility")
    object_primvar(m.GetPrim(), "karma:object:rendervisibility", Sdf.ValueTypeNames.String, "diffuse")
    b.render()
    assert not b.covered(0, 0), "Karma's rendervisibility is not read"
    m.GetPrim().RemoveProperty("primvars:karma:object:rendervisibility")
    b.render()
    assert b.covered(0, 0), "removing the attribute leaves the object hidden"
    b.close()


@scenario
def delete_everything():
    s = stage()
    quad(s)
    UsdLux.DomeLight.Define(s, "/dome")
    UsdLux.SphereLight.Define(s, "/l")
    instancer(s, [(1, 1, 0)])
    b = Bench(s, samples=4096)
    b.tick()
    b.close()  # the render is still running when the delegate goes away


if __name__ == "__main__":
    names = sys.argv[2:] or list(SCENARIOS)
    failed = []
    for name in names:
        print(f"== {name}", flush=True)
        try:
            SCENARIOS[name]()
            print("PASS", name, flush=True)
        except Exception:
            traceback.print_exc()
            print("FAIL", name, flush=True)
            failed.append(name)
    print(f"{len(names) - len(failed)}/{len(names)} scenarios passed")
    sys.exit(1 if failed else 0)
