"""Blender side of the M04 native node scenes: builds the scene of tests/scenes/<scene>/blender_spec.json (written by
tools/native_scenes.py) with Blender's own Cycles nodes, renders it and writes the mean / standard deviation of every
case's centre region. The Cycles core of Blender 5.x is newer than the delegate's 4.4.0, so these are references with a
tolerance, not bit-exact values.

    blender -b --python tools/blender_native_compare.py -- <blender_spec.json> <out.exr> <out.json>
"""
import json
import os
import sys

import bpy

spec_path, out_exr, out_json = sys.argv[sys.argv.index("--") + 1:][:3]
spec = json.load(open(spec_path))
CELL, PX, HALF = 32, 16, 10
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = 128
sc.cycles.use_denoising = False
sc.cycles.max_bounces = 7  # the delegate's defaults
sc.cycles.diffuse_bounces = sc.cycles.glossy_bounces = sc.cycles.transmission_bounces = 7
sc.cycles.volume_bounces = sc.cycles.transparent_max_bounces = 7
sc.render.image_settings.file_format = "OPEN_EXR"
sc.render.image_settings.color_depth = "32"
sc.render.resolution_x, sc.render.resolution_y = CELL * spec["cols"], CELL * spec["rows"]
sc.render.resolution_percentage = 100
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.type = "ORTHO"
cam.data.sensor_fit = "HORIZONTAL"
cam.data.ortho_scale = spec["cols"] * 2
cam.location = (0, 0, 20)
sc.collection.objects.link(cam)
sc.camera = cam
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = spec["dome"]
world.cycles_visibility.camera = False  # the delegate's dome light is not visible to the camera either
sc.world = world


# Cycles' socket names that Blender spells differently: ui name -> (Blender name, occurrence or None for the nth of the node)
ALIAS_IN = {"Closure1": ("Shader", 0), "Closure2": ("Shader", 1), "Fac": ("Factor", None), "Value1": ("Value", 0),
            "Value2": ("Value", 1), "Value3": ("Value", 2), "Bright": ("Brightness", None), "Vector1": ("Vector", 0),
            "Vector2": ("Vector", 1), "Vector3": ("Vector", 2)}
ALIAS_OUT = {"Closure": "Shader", "Fac": "Factor"}


def norm(name):
    return name.lower().replace(" ", "").replace("_", "")


def socket_by(sockets, spec_socket, nth, override):
    if isinstance(override, int):
        return sockets[override]
    if isinstance(override, str):
        return next(s for s in sockets if s.identifier == override)
    ui = spec_socket["ui"]
    if ui in ALIAS_IN:
        ui, fixed = ALIAS_IN[ui]
        nth = nth if fixed is None else fixed
    matches = [s for s in sockets if s.name == ui] or [s for s in sockets if norm(s.name) == norm(ui)]
    if not matches:
        raise KeyError(f"no Blender input {ui!r} among {[s.name for s in sockets]}")
    return matches[min(nth, len(matches) - 1)]


def output_by(outs, spec_out, override):
    if override is not None:
        return next(x for x in outs if x.identifier == override)
    ui = ALIAS_OUT.get(spec_out["ui"], spec_out["ui"])
    for x in outs:
        if x.name == ui or norm(x.name) == norm(ui):
            return x
    raise KeyError(f"no Blender output {ui!r} among {[x.name for x in outs]}")


def set_default(sock, value):
    if sock.type == "RGBA":
        sock.default_value = tuple(value) + (1.0,) if isinstance(value, (list, tuple)) else (value, value, value, 1.0)
    elif sock.type in ("VECTOR",):
        sock.default_value = tuple(value) if isinstance(value, (list, tuple)) else (value,) * 3
    elif sock.type == "BOOLEAN":
        sock.default_value = bool(value)
    elif sock.type == "INT":
        sock.default_value = int(value)
    else:
        sock.default_value = float(value)


def build_ramp(node, basis, points):
    ramp = node.color_ramp
    ramp.interpolation = "CONSTANT" if basis == "constant" else "LINEAR"
    while len(ramp.elements) < len(points):
        ramp.elements.new(0.5)
    for el, (pos, val) in zip(ramp.elements, points):
        el.position = pos
        el.color = tuple(val) + (1.0,) if isinstance(val, (list, tuple)) else (val, val, val, 1.0)


def make_mesh(case):
    x, y = case["x"], case["y"]
    if case["mesh"] == "box":
        s = 0.8
        verts = [(-s, -s, -s), (s, -s, -s), (s, s, -s), (-s, s, -s), (-s, -s, s), (s, -s, s), (s, s, s), (-s, s, s)]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    else:
        s = 0.9
        verts = [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)]
        faces = [(0, 1, 2, 3)]
    mesh = bpy.data.meshes.new(case["name"])
    mesh.from_pydata(verts, [], faces)
    if case["mesh"] != "box":
        uv = mesh.uv_layers.new(name="st")
        for loop, co in zip(mesh.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            uv.data[loop.index].uv = co
        col = mesh.color_attributes.new("displayColor", "FLOAT_COLOR", "POINT")
        for i, c in enumerate([(0.2, 0.4, 0.6), (0.2, 0.4, 0.6), (0.9, 0.5, 0.1), (0.9, 0.5, 0.1)]):
            col.data[i].color = c + (1.0,)
        h = mesh.attributes.new("height", "FLOAT", "POINT")
        for i, v in enumerate([0, 0.25, 1, 0.5]):
            h.data[i].value = v
    obj = bpy.data.objects.new(case["name"], mesh)
    obj.location = (x, y, 0)
    sc.collection.objects.link(obj)
    return obj


def build_material(case):
    mat = bpy.data.materials.new(case["name"])
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    made = {}
    for ns in case["nodes"]:
        n = nt.nodes.new(ns["bl"])
        for attr, value in ns["blp"].items():
            if attr == "image_path":  # relative to the scene folder (the spec's folder)
                n.image = bpy.data.images.load(os.path.join(os.path.dirname(os.path.abspath(spec_path)), value))
            else:
                setattr(n, attr, value)
        made[ns["name"]] = n
        if ns["type"] == "rgb_ramp":
            for _, (basis, points) in ns["ramps"].items():
                build_ramp(n, basis, points)
    for ns in case["nodes"]:
        n = made[ns["name"]]
        seen = {}
        for s in ns["in_sockets"]:
            if not s["linkable"]:
                continue
            nth = seen.get(s["ui"], 0)
            seen[s["ui"]] = nth + 1
            if s["name"] not in ns["inputs"]:
                continue
            value = ns["inputs"][s["name"]]
            sock = socket_by(n.inputs, s, nth, ns["blin"].get(s["name"]))
            if isinstance(value, str) and value.startswith("@"):
                src, out = value[1:].split(".")
                sn = next(o for o in case["nodes"] if o["name"] == src)
                osock = next(o for o in sn["out_sockets"] if o["name"] == out)
                outs = made[src].outputs
                nt.links.new(output_by(outs, osock, sn["blout"].get(out)), sock)
            else:
                set_default(sock, value)
    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    src, out = case["out"].split(".")
    sn = next(o for o in case["nodes"] if o["name"] == src)
    osock = next(o for o in sn["out_sockets"] if o["name"] == out)
    outs = made[src].outputs
    nt.links.new(output_by(outs, osock, sn["blout"].get(out)), out_node.inputs["Volume" if case["kind"] == "volume" else "Surface"])
    return mat


if spec.get("light"):
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = spec["light"][0]
    sc.collection.objects.link(sun)

for case in spec["cases"]:
    if case["skip"]:
        continue
    obj = make_mesh(case)
    try:
        obj.data.materials.append(build_material(case))
    except Exception as e:  # a node / socket / property without a Blender counterpart under that name: no reference
        import traceback
        print("BLENDER-SKIP", case["name"], type(e).__name__, str(e)[:200], traceback.format_exc().splitlines()[-3:])
        case["skip"] = True
        bpy.data.objects.remove(obj)
        continue
    if case.get("backdrop"):
        bd = bpy.data.objects.new("bd_" + case["name"], bpy.data.meshes.new("bd"))
        bd.data.from_pydata([(-0.95, -0.95, 0), (0.95, -0.95, 0), (0.95, 0.95, 0), (-0.95, 0.95, 0)], [], [(0, 1, 2, 3)])
        bd.location = (case["x"], case["y"], -3)
        sc.collection.objects.link(bd)
        bm = bpy.data.materials.new("bd")
        bm.use_nodes = True
        bm.node_tree.nodes.clear()
        em = bm.node_tree.nodes.new("ShaderNodeEmission")
        mo = bm.node_tree.nodes.new("ShaderNodeOutputMaterial")
        bm.node_tree.links.new(em.outputs[0], mo.inputs["Surface"])
        bd.data.materials.append(bm)

sc.render.filepath = out_exr
bpy.ops.render.render(write_still=True)

img = bpy.data.images.load(out_exr)
w, h = img.size
pixels = list(img.pixels)
rows, cols = spec["rows"], spec["cols"]
result = {}
for i, case in enumerate(spec["cases"]):
    if case["skip"]:
        continue
    px = CELL * cols // 2 + case["x"] * PX
    py = CELL * rows // 2 - case["y"] * PX
    vals = []
    for dy in range(-HALF, HALF):
        for dx in range(-HALF, HALF):
            x, y = int(px + dx), h - 1 - int(py + dy)
            o = (y * w + x) * 4
            vals.append(pixels[o:o + 3])
    n = len(vals)
    mean = [sum(v[c] for v in vals) / n for c in range(3)]
    std = [(sum((v[c] - mean[c]) ** 2 for v in vals) / n) ** 0.5 for c in range(3)]
    result[case["name"]] = {"mean": mean, "std": std}
json.dump(result, open(out_json, "w"), indent=1)
