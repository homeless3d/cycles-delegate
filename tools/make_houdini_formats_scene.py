#!/usr/bin/env hython
"""Writes tests/scenes/M05_houdini_formats: the volumes of Houdini geometry files that Karma reads, through HoudiniFieldAsset and
OpenVDBAsset prims. Run with hython (the assets are made with SOPs): hython tools/make_houdini_formats_scene.py
Density is uniform, so a ray through the 1-unit box shows exp(-density) on an emissive backdrop of 1 (absorption 1 * density)."""
import os

import hou

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "scenes", "M05_houdini_formats")
os.makedirs(OUT, exist_ok=True)
geo = hou.node("/obj").createNode("geo", "g")
count = [0]


def fresh(kind, name=None):
    count[0] += 1
    return geo.createNode(kind, f"{name or kind}{count[0]}")


def vol(name, value, **parms):
    v = fresh("volume")
    v.parm("name").set(name)
    v.parm("initialval1").set(value)
    for axis in "xyz":
        v.parm("size" + axis).set(1)
        v.parm("divs" + axis).set(10)
    v.parm("uniformsamples").set(0)
    for parm, x in parms.items():
        v.parm(parm).set(x)
    return v


def merged(*nodes):
    m = fresh("merge")
    for n in nodes:
        m.setNextInput(n)
    return m


def to_vdb(node):
    c = fresh("convertvdb")
    c.setInput(0, node)
    c.parm("conversion").set("vdb")
    return c


def save(node, name):
    node.geometry().saveToFile(os.path.join(OUT, name))


# primitive numbers: 0 density 1, 1 temperature 0.5, 2 flame 0.25, 3 density 0.125
fields = merged(vol("density", 1.0), vol("temperature", 0.5), vol("flame", 0.25), vol("density", 0.125))
for ext in ("bgeo.sc", "bgeo", "geo", "bgeo.gz"):
    save(fields, "vols." + ext)
vdbs = to_vdb(fields)
save(vdbs, "vdbs.bgeo.sc")
save(vdbs, "vdbs.vdb")
# six polygons before the volumes: fieldIndex counts every primitive
box = fresh("box")
for axis in "xyz":
    box.parm("size" + axis).set(0.1)
save(merged(box, vol("density", 1.0), vol("temperature", 0.5)), "polyfirst.bgeo.sc")
save(merged(to_vdb(vol("density", 0.25)), vol("density", 1.0)), "mixed.bgeo.sc")
save(vol("", 0.75), "unnamed.bgeo.sc")
pack = fresh("pack")
pack.setInput(0, fields)
save(pack, "packed.bgeo.sc")
turn = fresh("xform")
turn.setInput(0, vol("density", 1.0))
turn.parm("rz").set(45)
turn.parm("sx").set(0.7)
save(turn, "rotated.bgeo.sc")
tapered = vol("density", 1.0, taperx=0.3, tapery=0.3)
save(tapered, "taper.bgeo.sc")
save(to_vdb(tapered), "tapervdb.bgeo.sc")
sphere = fresh("sphere")
sphere.parm("type").set("poly")
for axis in "xyz":
    sphere.parm("rad" + axis).set(0.45)
fog = fresh("vdbfrompolygons")
fog.setInput(0, sphere)
fog.parm("voxelsize").set(0.02)
fog.parm("builddistance").set(0)
fog.parm("buildfog").set(1)
fog.parm("fogname").set("density")
save(fog, "sparse.bgeo.sc")
velocity = merged(vol("vel.x", 0.5), vol("vel.y", 0.0), vol("vel.z", 0.25))
vector = fresh("vdbvectormerge")
vector.setInput(0, to_vdb(velocity))
vector.parm("merge_name").set("vel") if vector.parm("merge_name") else None
save(vector, "velvdb.bgeo.sc")

H, O = "HoudiniFieldAsset", "OpenVDBAsset"
# label, prim type, file, fieldName, fieldIndex, density (None: no volume at all), comment for check.py
CASES = [
    ("density_0", H, "vols.bgeo.sc", "density", 0, 1.0),
    ("density_3", H, "vols.bgeo.sc", "density", 3, 0.125),  # as Solaris writes the second density
    ("temperature_1", H, "vols.bgeo.sc", "temperature", 1, 0.5),
    ("flame_2", H, "vols.bgeo.sc", "flame", 2, 0.25),
    ("noname_2", H, "vols.bgeo.sc", "", 2, 0.25),
    ("wrongname_1", H, "vols.bgeo.sc", "nope", 1, 0.5),
    ("outofrange_9", H, "vols.bgeo.sc", "", 9, None),
    ("uncompressed", H, "vols.bgeo", "density", 3, 0.125),
    ("ascii", H, "vols.geo", "density", 3, 0.125),
    ("gzip", H, "vols.bgeo.gz", "density", 3, 0.125),
    ("vdb_density_3", H, "vdbs.bgeo.sc", "density", 3, 0.125),
    ("vdb_temperature_1", H, "vdbs.bgeo.sc", "temperature", 1, 0.5),
    ("hfa_on_vdb_file", H, "vdbs.vdb", "", 1, 0.5),
    ("ova_on_vdb_file", O, "vdbs.vdb", "temperature", 0, 0.5),
    ("ova_second_density", O, "vdbs.vdb", "density", 1, 0.125),
    ("poly_6", H, "polyfirst.bgeo.sc", "density", 6, 1.0),
    ("poly_7", H, "polyfirst.bgeo.sc", "temperature", 7, 0.5),
    ("poly_0", H, "polyfirst.bgeo.sc", "", 0, None),  # primitive 0 is a polygon
    ("mixed_vdb", H, "mixed.bgeo.sc", "density", 0, 0.25),
    ("mixed_volume", H, "mixed.bgeo.sc", "density", 1, 1.0),
    ("unnamed", H, "unnamed.bgeo.sc", "density", 0, 0.75),
    ("packed", H, "packed.bgeo.sc", "temperature", 1, None),  # packed primitives: neither renderer unpacks them
    ("rotated", H, "rotated.bgeo.sc", "density", 0, "rotated"),
    ("taper", H, "taper.bgeo.sc", "density", 0, "taper"),
    ("taper_vdb", H, "tapervdb.bgeo.sc", "density", 0, "taper"),
    ("sparse", H, "sparse.bgeo.sc", "density", 0, "sphere"),
    ("hand_named", H, "vols.bgeo.sc", "temperature", 0, 0.5),  # the name decides; Karma ignores it and reads density 1
    ("vector", H, "velvdb.bgeo.sc", "vel", 0, "vector"),
]
# A file that does not exist, and a grid name a .vdb does not have: no volume (Cycles' volume mesh used to crash on these)
CASES += [("missing_file", H, "missing.bgeo.sc", "density", 0, None), ("no_such_grid", O, "vdbs.vdb", "nope", 0, None)]
COLS, PX = 7, 24
ROWS = (len(CASES) + COLS - 1) // COLS
HEADER = """Volumes of Houdini geometry through HoudiniFieldAsset / OpenVDBAsset: named volumes and OpenVDB primitives in .bgeo.sc, .bgeo, .geo,
.bgeo.gz and .vdb, fieldIndex as Solaris writes it (the number of the primitive in the file, every primitive counts), tiles of a sparse VDB,
a vector VDB read as a colour, rotated and tapered transforms. Each cell is a 1-unit box on an emissive backdrop; the volume is an absorption of
1 * density, so the middle of a uniform box shows exp(-density) (analytic), and a cell with no volume shows 1."""
scene = ['#usda 1.0\n(\n    defaultPrim = "World"\n    metersPerUnit = 1\n    upAxis = "Y"\n    renderSettingsPrimPath = "/Render/settings"\n)\n\n']
scene += ["# " + line + "\n" for line in HEADER.splitlines()]
scene.append(f'''def Xform "World"
{{
    def Camera "cam"
    {{
        token projection = "orthographic"
        float horizontalAperture = {COLS * 20}
        float verticalAperture = {ROWS * 20}
        float focalLength = 50
        double3 xformOp:translate = (0, 0, 10)
        uniform token[] xformOpOrder = ["xformOp:translate"]
    }}

    def DistantLight "dark"
    {{
        float inputs:intensity = 0
    }}

    def Scope "Materials"
    {{
        def Material "m"
        {{
            token outputs:volume.connect = </World/Materials/m/vol.outputs:out>
            def Shader "vol"
            {{
                uniform token info:id = "kma_volume"
                color3f inputs:absorption.connect = </World/Materials/m/a.outputs:out>
                token outputs:out
            }}
            def Shader "d"
            {{
                uniform token info:id = "ND_geompropvalue_float"
                string inputs:geomprop = "density"
                float outputs:out
            }}
            def Shader "a"
            {{
                uniform token info:id = "ND_multiply_color3FA"
                color3f inputs:in1 = (1, 1, 1)
                float inputs:in2.connect = </World/Materials/m/d.outputs:out>
                color3f outputs:out
            }}
        }}
        def Material "rgb"
        {{
            token outputs:volume.connect = </World/Materials/rgb/vol.outputs:out>
            def Shader "vol"
            {{
                uniform token info:id = "kma_volume"
                color3f inputs:absorption.connect = </World/Materials/rgb/d.outputs:out>
                token outputs:out
            }}
            def Shader "d"
            {{
                uniform token info:id = "ND_geompropvalue_color3"
                string inputs:geomprop = "density"
                color3f outputs:out
            }}
        }}
        def Material "backdrop"
        {{
            token outputs:surface.connect = </World/Materials/backdrop/surf.outputs:surface>
            def Shader "surf"
            {{
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor = (0, 0, 0)
                color3f inputs:emissiveColor = (1, 1, 1)
                token outputs:surface
            }}
        }}
    }}

    def Mesh "backdrop" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        int[] faceVertexCounts = [4]
        int[] faceVertexIndices = [0, 1, 2, 3]
        point3f[] points = [(-90, -90, -5), (90, -90, -5), (90, 90, -5), (-90, 90, -5)]
        uniform token subdivisionScheme = "none"
        rel material:binding = </World/Materials/backdrop>
    }}

''')
for i, (label, kind, path, name, index, want) in enumerate(CASES):
    x, y = (i % COLS - (COLS - 1) / 2) * 2, ((ROWS - 1) / 2 - i // COLS) * 2
    material = "rgb" if want == "vector" else "m"
    scene.append(f'''    def Volume "{label}" (
        prepend apiSchemas = ["MaterialBindingAPI"]
    )
    {{
        rel material:binding = </World/Materials/{material}>
        rel field:density = </World/{label}/f>
        double3 xformOp:translate = ({x}, {y}, 0)
        uniform token[] xformOpOrder = ["xformOp:translate"]
        def {kind} "f"
        {{
            asset filePath = @./{path}@
            token fieldName = "{name}"
            int fieldIndex = {index}
        }}
    }}

''')
scene.append(f'''}}

def Scope "Render"
{{
    def RenderSettings "settings"
    {{
        rel camera = </World/cam>
        int2 resolution = ({COLS * PX}, {ROWS * PX})
        rel products = </Render/product>
    }}

    def RenderProduct "product"
    {{
        token productName = "M05_houdini_formats.exr"
        rel orderedVars = </Render/color>
    }}

    def RenderVar "color"
    {{
        uniform token dataType = "color4f"
        uniform string sourceName = "color"
        uniform token sourceType = "raw"
        string driver:parameters:aov:husk:name = "color"
    }}
}}
''')
open(os.path.join(OUT, "scene.usda"), "w").write("".join(scene))

check = ["# hython check (generated by tools/make_houdini_formats_scene.py)\n"]
check += ["# " + line + "\n" for line in HEADER.splitlines()]
check.append(f"""# Karma 21 and 22 read the same primitives, with two exceptions noted in docs/karma_parity.md: Karma ignores fieldName (hand_named shows density 1
# there) and its transmittance is noisy per object (0.36 to 0.41 for exp(-1)).
import math
import sys
import OpenImageIO as oiio

img = oiio.ImageBuf(sys.argv[1])
assert (img.spec().width, img.spec().height) == ({COLS * PX}, {ROWS * PX})
CELL = {PX}


def cell(i, dx=0, dy=0):
    x, y = (i % {COLS}) * CELL + CELL // 2 + dx, (i // {COLS}) * CELL + CELL // 2 + dy
    pix = [img.getpixel(x + a, y + b)[:3] for a in (-1, 0) for b in (-1, 0)]
    return [sum(p[c] for p in pix) / 4 for c in range(3)]


CASES = {[(c[0], c[5]) for c in CASES]!r}
for i, (label, want) in enumerate(CASES):
    r, g, b = cell(i)
    if want is None:  # no volume: the backdrop, in the middle and across the cell
        assert abs(r - 1.0) < 0.01, f"{{label}}: {{r:.3f}} must show the backdrop"
    elif isinstance(want, float):
        assert abs(r - math.exp(-want)) < 0.02, f"{{label}}: {{r:.3f}}, analytic {{math.exp(-want):.3f}}"
    elif want == "vector":  # vel = (0.5, 0, 0.25), absorption per channel
        assert abs(r - math.exp(-0.5)) < 0.02 and abs(g - 1.0) < 0.02 and abs(b - math.exp(-0.25)) < 0.02, f"{{label}}: {{r:.3f}} {{g:.3f}} {{b:.3f}}"
    elif want == "rotated":  # a box turned 45 degrees about z and squashed along x: a ray in the middle still crosses 1 unit
        assert abs(r - math.exp(-1.0)) < 0.02, f"{{label}}: {{r:.3f}}"
    elif want == "taper":  # the far side (z = -0.5) keeps its size, the near side is 0.3 of it: the ray in the middle crosses all of it
        assert abs(r - math.exp(-1.0)) < 0.03, f"{{label}}: {{r:.3f}}"
        assert cell(i, 8, 0)[0] > r + 0.1, f"{{label}}: the box must narrow towards the camera"
    elif want == "sphere":  # fog sphere of radius 0.45 with a soft band at its surface, sparse tiles included: Karma 22 measures 0.453
        assert abs(r - 0.452) < 0.02, f"{{label}}: {{r:.3f}}"
        assert cell(i, 11, 0)[0] > 0.97, f"{{label}}: outside the sphere"
print("M05_houdini_formats OK")
""")
open(os.path.join(OUT, "check.py"), "w").write("".join(check))
