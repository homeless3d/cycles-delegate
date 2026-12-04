"""Blender (headless) reads M07_cryptomatte.exr with its own Cryptomatte compositor node and extracts mattes.

blender -b --factory-startup --python tests/blender/cryptomatte_matte.py -- <exr>

Independent reader: Blender decodes the layers CryptoObject00.., CryptoMaterial00.. of the multi-part EXR, hashes the names with
MurmurHash3 and returns the coverage. M07_cryptomatte has /World/objA at pixels 0..11 (12 is half A, half B), /World/objB at
13..23, /World/objC at 24..31, material "one" on A and B and "two" on C (row y = 16 of a 32 x 32 image).
Exits with status 1 when a matte is wrong."""
import os
import sys
import tempfile

import bpy

path = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
out_dir = tempfile.mkdtemp(prefix="cryptomatte_blender_")
wanted = [
    ("CryptoObject", "/World/objA", lambda x: 1.0 if x <= 11 else 0.5 if x == 12 else 0.0),
    ("CryptoObject", "/World/objB", lambda x: 0.5 if x == 12 else 1.0 if 13 <= x <= 23 else 0.0),
    ("CryptoObject", "/World/objC", lambda x: 1.0 if x >= 24 else 0.0),
    ("CryptoMaterial", "/World/Materials/one", lambda x: 1.0 if x <= 23 else 0.0),
    ("CryptoMaterial", "/World/Materials/two", lambda x: 1.0 if x >= 24 else 0.0),
    ("CryptoAsset", "Hero", lambda x: 1.0 if x <= 23 else 0.0),
]
failed = False
for layer, name, expected in wanted:
    for old in list(bpy.data.node_groups):
        bpy.data.node_groups.remove(old)
    scene = bpy.context.scene
    img = bpy.data.images.get("exr") or bpy.data.images.load(path)
    img.name = "exr"
    scene.render.resolution_x = scene.render.resolution_y = 32
    scene.render.resolution_percentage = 100
    tree = bpy.data.node_groups.new("comp", "CompositorNodeTree")
    scene.compositing_node_group = tree
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    source = tree.nodes.new("CompositorNodeImage")
    source.image = img
    node = tree.nodes.new("CompositorNodeCryptomatteV2")
    node.source = "IMAGE"
    node.image = img
    node.layer_name = layer
    node.matte_id = name
    tree.links.new(source.outputs["C"], node.inputs["Image"])
    group_out = tree.nodes.new("NodeGroupOutput")
    tree.links.new(node.outputs["Matte"], group_out.inputs["Image"])
    if scene.camera is None:
        scene.camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
        scene.collection.objects.link(scene.camera)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.render.use_compositing = True
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"
    result_path = os.path.join(out_dir, layer + "_" + name.strip("/").replace("/", "_") + ".exr")
    scene.render.filepath = result_path
    bpy.ops.render.render(write_still=True)
    result = bpy.data.images.load(result_path)
    pixels = list(result.pixels)
    width = result.size[0]
    row = [pixels[(16 * width + x) * 4] for x in range(32)]  # linear values: the matte as the specification defines it
    bad = [x for x in range(32) if abs(row[x] - expected(x)) > 0.2]
    print("%-14s %-22s %s" % (layer, name, "OK" if not bad else "WRONG at pixels %s: %s" % (bad, [round(row[x], 2) for x in bad])))
    failed |= bool(bad)
sys.exit(1 if failed else 0)
