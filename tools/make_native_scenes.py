#!/usr/bin/env python3
"""Writes the native Cycles node scenes (tests/scenes/M04_native_*) and, with --blender, measures the references in Blender.

    python3 tools/make_native_scenes.py [group ...]            writes scene.usda, blender_spec.json, expected.json, check.py
    python3 tools/make_native_scenes.py --blender [group ...]  also renders the Blender scenes (blender -b) and stores the
                                                               mean / std of every case in expected.json ("blender")

Cases are defined with tools/native_scenes.py; see there for the model. Groups: closures, textures, converters, inputs,
shaders, volume, normals.
"""
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from native_scenes import ROOT, Case, N, box_mesh, write_scene  # noqa: E402

BL = {
    "principled_bsdf": "ShaderNodeBsdfPrincipled", "diffuse_bsdf": "ShaderNodeBsdfDiffuse", "glossy_bsdf": "ShaderNodeBsdfGlossy",
    "metallic_bsdf": "ShaderNodeBsdfMetallic", "glass_bsdf": "ShaderNodeBsdfGlass", "refraction_bsdf": "ShaderNodeBsdfRefraction",
    "translucent_bsdf": "ShaderNodeBsdfTranslucent", "transparent_bsdf": "ShaderNodeBsdfTransparent", "sheen_bsdf": "ShaderNodeBsdfSheen",
    "toon_bsdf": "ShaderNodeBsdfToon", "hair_bsdf": "ShaderNodeBsdfHair", "principled_hair_bsdf": "ShaderNodeBsdfHairPrincipled",
    "subsurface_scattering": "ShaderNodeSubsurfaceScattering", "emission": "ShaderNodeEmission", "holdout": "ShaderNodeHoldout",
    "mix_closure": "ShaderNodeMixShader", "add_closure": "ShaderNodeAddShader", "absorption_volume": "ShaderNodeVolumeAbsorption",
    "scatter_volume": "ShaderNodeVolumeScatter", "principled_volume": "ShaderNodeVolumePrincipled",
    "image_texture": "ShaderNodeTexImage", "noise_texture": "ShaderNodeTexNoise", "voronoi_texture": "ShaderNodeTexVoronoi",
    "wave_texture": "ShaderNodeTexWave", "magic_texture": "ShaderNodeTexMagic", "gradient_texture": "ShaderNodeTexGradient",
    "checker_texture": "ShaderNodeTexChecker", "brick_texture": "ShaderNodeTexBrick", "gabor_texture": "ShaderNodeTexGabor",
    "white_noise_texture": "ShaderNodeTexWhiteNoise", "sky_texture": "ShaderNodeTexSky",
    "mix_color": "ShaderNodeMix", "mix_float": "ShaderNodeMix", "mix_vector": "ShaderNodeMix", "invert": "ShaderNodeInvert",
    "hsv": "ShaderNodeHueSaturation", "gamma": "ShaderNodeGamma", "brightness_contrast": "ShaderNodeBrightContrast",
    "mapping": "ShaderNodeMapping", "normal_map": "ShaderNodeNormalMap", "bump": "ShaderNodeBump",
    "vector_rotate": "ShaderNodeVectorRotate", "math": "ShaderNodeMath", "vector_math": "ShaderNodeVectorMath",
    "clamp": "ShaderNodeClamp", "map_range": "ShaderNodeMapRange", "rgb_ramp": "ShaderNodeValToRGB", "blackbody": "ShaderNodeBlackbody",
    "wavelength": "ShaderNodeWavelength", "combine_color": "ShaderNodeCombineColor", "separate_color": "ShaderNodeSeparateColor",
    "combine_xyz": "ShaderNodeCombineXYZ", "separate_xyz": "ShaderNodeSeparateXYZ", "rgb_to_bw": "ShaderNodeRGBToBW",
    "ambient_occlusion": "ShaderNodeAmbientOcclusion", "attribute": "ShaderNodeAttribute", "bevel": "ShaderNodeBevel",
    "camera_info": "ShaderNodeCameraData", "fresnel": "ShaderNodeFresnel", "geometry": "ShaderNodeNewGeometry",
    "layer_weight": "ShaderNodeLayerWeight", "light_path": "ShaderNodeLightPath", "object_info": "ShaderNodeObjectInfo",
    "tangent": "ShaderNodeTangent", "texture_coordinate": "ShaderNodeTexCoord", "uvmap": "ShaderNodeUVMap",
    "vertex_color": "ShaderNodeVertexColor", "hair_info": "ShaderNodeHairInfo", "particle_info": "ShaderNodeParticleInfo",
    "point_info": "ShaderNodePointInfo", "volume_info": "ShaderNodeVolumeInfo", "vector_transform": "ShaderNodeVectorTransform",
    "ies_light": "ShaderNodeTexIES", "environment_texture": "ShaderNodeTexEnvironment", "wireframe": "ShaderNodeWireframe", "light_falloff": "ShaderNodeLightFalloff",
}


def node(name, ntype, inputs=None, **kw):
    return N(name, ntype, inputs, bl=kw.pop("bl", BL.get(ntype)), **kw)


def one(name, ntype, inputs, out, want=None, blp=None, blin=None, blout=None, **kw):
    """A case with a single node `n`."""
    return Case(name, [node("n", ntype, inputs, blp=blp, blin=blin, blout=blout)], "n." + out, want=want, **kw)


# ------------------------------------------------------------------------------------------------ closures (the prototype)
def closures():
    emit = lambda n, c, s: node(n, "emission", {"color": c, "strength": s})
    cases = [
        one("emission", "emission", {"color": (0.2, 0.5, 0.8), "strength": 2.0}, "emission", kind="surface",
            want=[0.4, 1.0, 1.6]),
        Case("mix", [emit("a", (1.0, 0.0, 0.0), 1.0), emit("b", (0.0, 0.0, 1.0), 1.0),
                     node("m", "mix_closure", {"fac": 0.25, "closure1": "@a.emission", "closure2": "@b.emission"})],
             "m.closure", want=[0.75, 0.0, 0.25], kind="surface"),
        one("diffuse", "principled_bsdf", {"base_color": (0.8, 0.4, 0.2), "roughness": 1.0, "specular_ior_level": 0.0}, "BSDF",
            want=[0.8, 0.4, 0.2], kind="surface"),
        one("glow", "principled_bsdf", {"base_color": (0.0, 0.0, 0.0), "specular_ior_level": 0.0, "emission_color": (0.0, 1.0, 0.0),
                                       "emission_strength": 1.0}, "BSDF", want=[0.0, 1.0, 0.0], kind="surface"),
        Case("add", [emit("a", (0.3, 0.1, 0.0), 1.0), emit("b", (0.1, 0.2, 0.5), 2.0),
                     node("m", "add_closure", {"closure1": "@a.emission", "closure2": "@b.emission"})],
             "m.closure", want=[0.5, 0.5, 1.0], kind="surface"),
    ]
    write_scene("M04_native_closures", cases, 3, "Emission, Mix Shader, Add Shader, Principled BSDF as native Cycles nodes (dome 1)")


# ------------------------------------------------------------------------------------------------------------- textures
def textures():
    P = {"scale": 4.0}
    cases = [
        one("noise_3d_fbm", "noise_texture", {"scale": 4.0, "detail": 2.0}, "fac", blp={"noise_dimensions": "3D", "noise_type": "FBM"}),
        one("noise_color", "noise_texture", {"scale": 4.0}, "color", blp={"noise_dimensions": "3D", "noise_type": "FBM"}),
        one("noise_2d", "noise_texture", {"scale": 6.0, "dimensions": "2D"}, "fac", blp={"noise_dimensions": "2D", "noise_type": "FBM"}),
        one("noise_4d", "noise_texture", {"scale": 4.0, "dimensions": "4D", "w": 0.3}, "fac", blp={"noise_dimensions": "4D", "noise_type": "FBM"}),
        one("noise_multifractal", "noise_texture", {"scale": 4.0, "type": "multifractal", "detail": 3.0}, "fac",
            blp={"noise_dimensions": "3D", "noise_type": "MULTIFRACTAL"}),
        one("noise_distort", "noise_texture", {"scale": 4.0, "distortion": 1.5, "roughness": 0.7}, "fac",
            blp={"noise_dimensions": "3D", "noise_type": "FBM"}),
        one("noise_nonormalize", "noise_texture", {"scale": 4.0, "use_normalize": False}, "fac",
            blp={"noise_dimensions": "3D", "noise_type": "FBM", "normalize": False}),
        one("voronoi_f1", "voronoi_texture", {"scale": 4.0}, "distance", tol=0.10,
            blp={"voronoi_dimensions": "3D", "feature": "F1", "distance": "EUCLIDEAN"}),
        one("voronoi_color", "voronoi_texture", {"scale": 4.0}, "color", tol=0.30, std_tol=0.5,
            blp={"voronoi_dimensions": "3D", "feature": "F1", "distance": "EUCLIDEAN"}),
        one("voronoi_f2_manhattan", "voronoi_texture", {"scale": 4.0, "feature": "f2", "metric": "manhattan"}, "distance", tol=0.10,
            blp={"voronoi_dimensions": "3D", "feature": "F2", "distance": "MANHATTAN"}),
        one("voronoi_smooth", "voronoi_texture", {"scale": 4.0, "feature": "smooth_f1", "smoothness": 0.5}, "distance",
            blp={"voronoi_dimensions": "3D", "feature": "SMOOTH_F1", "distance": "EUCLIDEAN"}),
        one("voronoi_edge", "voronoi_texture", {"scale": 4.0, "feature": "distance_to_edge"}, "distance",
            blp={"voronoi_dimensions": "3D", "feature": "DISTANCE_TO_EDGE", "distance": "EUCLIDEAN"}),
        one("voronoi_nsphere", "voronoi_texture", {"scale": 4.0, "feature": "n_sphere_radius"}, "radius", tol=0.10, std_tol=0.8,
            blp={"voronoi_dimensions": "3D", "feature": "N_SPHERE_RADIUS", "distance": "EUCLIDEAN"}),
        one("voronoi_2d", "voronoi_texture", {"scale": 5.0, "dimensions": "2D"}, "distance",
            blp={"voronoi_dimensions": "2D", "feature": "F1", "distance": "EUCLIDEAN"}),
        one("wave_bands_sine", "wave_texture", {"scale": 3.0, "distortion": 0.0}, "fac",
            blp={"wave_type": "BANDS", "bands_direction": "X", "wave_profile": "SIN"}),
        one("wave_rings_saw", "wave_texture", {"scale": 3.0, "distortion": 2.0, "detail": 2.0, "wave_type": "rings", "profile": "saw"}, "fac", tol=0.08, std_tol=0.5,
            blp={"wave_type": "RINGS", "rings_direction": "X", "wave_profile": "SAW"}),
        one("wave_diagonal_tri", "wave_texture", {"scale": 4.0, "bands_direction": "diagonal", "profile": "tri"}, "fac",
            blp={"wave_type": "BANDS", "bands_direction": "DIAGONAL", "wave_profile": "TRI"}),
        one("magic", "magic_texture", {"scale": 3.0, "depth": 3, "distortion": 1.0}, "color", blp={"turbulence_depth": 3}),
        one("gradient_linear", "gradient_texture", {}, "fac", want=None, blp={"gradient_type": "LINEAR"}),
        one("gradient_quadratic", "gradient_texture", {"gradient_type": "quadratic"}, "fac", blp={"gradient_type": "QUADRATIC"}),
        one("gradient_spherical", "gradient_texture", {"gradient_type": "spherical"}, "fac", blp={"gradient_type": "SPHERICAL"}),
        one("gradient_radial", "gradient_texture", {"gradient_type": "radial"}, "fac", blp={"gradient_type": "RADIAL"}),
        one("gradient_easing", "gradient_texture", {"gradient_type": "easing"}, "fac", blp={"gradient_type": "EASING"}),
        one("checker", "checker_texture", {"scale": 3.0, "color1": (0.9, 0.2, 0.1), "color2": (0.1, 0.2, 0.9)}, "color"),
        one("checker_fac", "checker_texture", {"scale": 4.0}, "fac"),
        one("brick", "brick_texture", {"scale": 3.0, "color1": (0.8, 0.3, 0.1), "color2": (0.6, 0.2, 0.1), "mortar": (0.9, 0.9, 0.9),
                                      "mortar_size": 0.03, "bias": 0.0, "brick_width": 0.5, "row_height": 0.25}, "color", std_tol=0.7),
        one("brick_offset", "brick_texture", {"scale": 3.0, "offset": 0.25, "squash": 1.5, "offset_frequency": 3}, "fac", std_tol=0.7,
            blp={"offset": 0.25, "squash": 1.5, "offset_frequency": 3, "squash_frequency": 2}),
        one("white_noise_3d", "white_noise_texture", {}, "value", blp={"noise_dimensions": "3D"}),
        one("white_noise_color", "white_noise_texture", {"dimensions": "2D"}, "color", blp={"noise_dimensions": "2D"}),
        one("gabor_2d", "gabor_texture", {"scale": 6.0, "type": "2D"}, "value", blp={"gabor_type": "2D"}, skip_blender=False),
        Case("noise_mapping", [node("tc", "texture_coordinate", {}),
                               node("map", "mapping", {"vector": "@tc.object", "scale": (2.0, 2.0, 2.0), "location": (0.3, 0.0, 0.0)},
                                    blp={"vector_type": "POINT"}, blin={"vector": "Vector"}, blout={"vector": "Vector"}),
                               node("n", "checker_texture", {"vector": "@map.vector", "scale": 1.0, "color1": (0.8, 0.8, 0.8), "color2": (0.2, 0.2, 0.2)}, blp={})],
             "n.color"),
    ]
    cases.append(Case("noise_ramp_chain", [
        node("geo", "geometry", {}),
        node("noise", "noise_texture", {"vector": "@geo.position", "scale": 3.0}, blp={"noise_dimensions": "3D", "noise_type": "FBM"}),
        node("ramp", "rgb_ramp", {"fac": "@noise.fac"}, ramps={"ramp": ("linear", [(0.0, (0.0, 0.0, 0.5)), (1.0, (1.0, 0.5, 0.0))])})],
        "ramp.color"))
    # image texture: a small sRGB PNG
    from PIL import Image
    img = Image.new("RGB", (4, 4))
    for y in range(4):
        for x in range(4):
            img.putpixel((x, y), (60 * x + 20, 60 * y + 20, 128 if (x + y) % 2 else 40))
    d = os.path.join(ROOT, "tests", "scenes", "M04_native_textures")
    os.makedirs(d, exist_ok=True)
    img.save(os.path.join(d, "native.png"))
    flat = Image.new("RGB", (4, 4), (128, 64, 200))
    flat.save(os.path.join(d, "flat.png"))
    cases += [
        one("image_flat_raw", "image_texture", {"filename": "flat.png", "interpolation": "closest", "colorspace": "raw"}, "color",
            want=[128 / 255, 64 / 255, 200 / 255], skip_blender=True),
        one("image_flat_srgb", "image_texture", {"filename": "flat.png", "interpolation": "closest", "colorspace": "sRGB"}, "color",
            want=[((v / 255 + 0.055) / 1.055) ** 2.4 for v in (128, 64, 200)], skip_blender=True),
        one("image_closest", "image_texture", {"filename": "native.png", "interpolation": "closest"}, "color",
            blp={"image_path": "native.png", "interpolation": "Closest"}),
        one("image_linear", "image_texture", {"filename": "native.png", "interpolation": "linear"}, "color",
            blp={"image_path": "native.png", "interpolation": "Linear"}),
    ]
    write_scene("M04_native_textures", cases, 6, "Native Cycles texture nodes on the default generated coordinates; compared with Blender")


# ----------------------------------------------------------------------------------------------------------- converters
def converters():
    cases = []

    def math_case(op, bl, a, b=None, c=None, want=None, name=None, **inputs):
        ins = {"math_type": op, "value1": a}
        if b is not None:
            ins["value2"] = b
        if c is not None:
            ins["value3"] = c
        ins.update(inputs)
        cases.append(one("math_" + (name or op), "math", ins, "value", want=want, blp={"operation": bl, "use_clamp": bool(inputs.get("use_clamp"))}))

    math_case("add", "ADD", 0.3, 0.4, want=0.7)
    math_case("subtract", "SUBTRACT", 0.9, 0.35, want=0.55)
    math_case("multiply", "MULTIPLY", 0.5, 0.6, want=0.3)
    math_case("divide", "DIVIDE", 0.6, 0.8, want=0.75)
    math_case("sine", "SINE", 0.5, want=math.sin(0.5))
    math_case("cosine", "COSINE", 0.5, want=math.cos(0.5))
    math_case("power", "POWER", 0.6, 2.0, want=0.36)
    math_case("logarithm", "LOGARITHM", 8.0, 2.0, want=3.0)
    math_case("minimum", "MINIMUM", 0.3, 0.8, want=0.3)
    math_case("maximum", "MAXIMUM", 0.3, 0.8, want=0.8)
    math_case("round", "ROUND", 0.6, want=1.0)
    math_case("less_than", "LESS_THAN", 0.3, 0.8, want=1.0)
    math_case("modulo", "MODULO", 0.7, 0.3, want=0.1)
    math_case("absolute", "ABSOLUTE", -0.4, want=0.4)
    math_case("floor", "FLOOR", 1.6, want=1.0)
    math_case("fraction", "FRACT", 1.6, want=0.6)
    math_case("sqrt", "SQRT", 0.25, want=0.5)
    math_case("snap", "SNAP", 0.77, 0.25, want=0.75)
    math_case("wrap", "WRAP", 1.3, 0.0, 1.0, want=0.3)
    math_case("compare", "COMPARE", 0.5, 0.52, 0.05, want=1.0)
    math_case("multiply_add", "MULTIPLY_ADD", 0.5, 0.5, 0.1, want=0.35)
    math_case("pingpong", "PINGPONG", 1.3, 1.0, want=0.7)
    math_case("smoothmin", "SMOOTH_MIN", 0.5, 0.6, 0.2, want=0.4875)
    math_case("add", "ADD", 0.8, 0.9, want=1.0, use_clamp=True, name="clamped_add")

    def vec(op, bl, a, b=None, c=None, out="vector", want=None, **inputs):
        ins = {"math_type": op, "vector1": a}
        if b is not None:
            ins["vector2"] = b
        if c is not None:
            ins["vector3"] = c
        ins.update(inputs)
        cases.append(one("vec_" + op, "vector_math", ins, out, want=want, blp={"operation": bl},
                         blin={"vector1": 0, "vector2": 1, "vector3": 2, "scale": 3}))

    vec("add", "ADD", (0.1, 0.2, 0.3), (0.2, 0.3, 0.4), want=[0.3, 0.5, 0.7])
    vec("multiply", "MULTIPLY", (0.5, 0.6, 0.7), (0.5, 0.5, 0.5), want=[0.25, 0.3, 0.35])
    vec("cross_product", "CROSS_PRODUCT", (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), want=[0.0, 0.0, 1.0])
    vec("dot_product", "DOT_PRODUCT", (0.5, 0.5, 0.0), (0.5, 0.4, 0.3), out="value", want=0.45)
    vec("length", "LENGTH", (0.3, 0.4, 0.0), out="value", want=0.5)
    vec("normalize", "NORMALIZE", (0.0, 0.0, 2.0), want=[0.0, 0.0, 1.0])
    vec("scale", "SCALE", (0.2, 0.4, 0.6), scale=0.5, want=[0.1, 0.2, 0.3])
    vec("snap", "SNAP", (0.37, 0.52, 0.8), (0.25, 0.25, 0.25), want=[0.25, 0.5, 0.75])
    vec("reflect", "REFLECT", (0.6, -0.8, 0.0), (0.0, 1.0, 0.0), want=[0.6, 0.8, 0.0])
    vec("distance", "DISTANCE", (0.0, 0.0, 0.0), (0.3, 0.4, 0.0), out="value", want=0.5)

    cases += [
        one("clamp_minmax", "clamp", {"value": 1.4, "min": 0.2, "max": 0.7}, "result", want=0.7, blp={"clamp_type": "MINMAX"}),
        one("clamp_range", "clamp", {"clamp_type": "range", "value": 0.1, "min": 0.8, "max": 0.3}, "result", want=0.3, blp={"clamp_type": "RANGE"}),
        one("map_range_linear", "map_range", {"value": 0.25, "from_min": 0.0, "from_max": 0.5, "to_min": 0.2, "to_max": 0.8}, "result",
            want=0.5, blp={"interpolation_type": "LINEAR"}),
        one("map_range_stepped", "map_range", {"range_type": "stepped", "value": 0.6, "steps": 4.0}, "result", want=0.75,
            blp={"interpolation_type": "STEPPED"}),
        one("map_range_smoothstep", "map_range", {"range_type": "smoothstep", "value": 0.25}, "result", want=0.15625,
            blp={"interpolation_type": "SMOOTHSTEP"}),
        one("mix_multiply", "mix_color", {"blend_type": "multiply", "fac": 1.0, "a": (0.5, 0.8, 0.2), "b": (0.5, 0.5, 1.0)}, "result",
            want=[0.25, 0.4, 0.2], blp={"data_type": "RGBA", "blend_type": "MULTIPLY"},
            blin={"fac": "Factor_Float", "a": "A_Color", "b": "B_Color"}, blout={"result": "Result_Color"}),
        one("mix_mix", "mix_color", {"fac": 0.25, "a": (1.0, 0.0, 0.0), "b": (0.0, 0.0, 1.0)}, "result", want=[0.75, 0.0, 0.25],
            blp={"data_type": "RGBA", "blend_type": "MIX"}, blin={"fac": "Factor_Float", "a": "A_Color", "b": "B_Color"},
            blout={"result": "Result_Color"}),
        one("mix_overlay", "mix_color", {"blend_type": "overlay", "fac": 1.0, "a": (0.3, 0.6, 0.9), "b": (0.5, 0.5, 0.5)}, "result",
            blp={"data_type": "RGBA", "blend_type": "OVERLAY"}, blin={"fac": "Factor_Float", "a": "A_Color", "b": "B_Color"},
            blout={"result": "Result_Color"}),
        one("mix_screen", "mix_color", {"blend_type": "screen", "fac": 1.0, "a": (0.3, 0.6, 0.9), "b": (0.5, 0.5, 0.5)}, "result",
            blp={"data_type": "RGBA", "blend_type": "SCREEN"}, blin={"fac": "Factor_Float", "a": "A_Color", "b": "B_Color"},
            blout={"result": "Result_Color"}),
        one("mix_hue", "mix_color", {"blend_type": "hue", "fac": 1.0, "a": (0.3, 0.6, 0.9), "b": (0.9, 0.2, 0.2)}, "result",
            blp={"data_type": "RGBA", "blend_type": "HUE"}, blin={"fac": "Factor_Float", "a": "A_Color", "b": "B_Color"},
            blout={"result": "Result_Color"}),
        one("mix_float", "mix_float", {"fac": 0.25, "a": 0.2, "b": 0.6}, "result", want=0.3, blp={"data_type": "FLOAT"},
            blin={"fac": "Factor_Float", "a": "A_Float", "b": "B_Float"}, blout={"result": "Result_Float"}),
        one("mix_vector", "mix_vector", {"fac": 0.5, "a": (0.2, 0.4, 0.0), "b": (0.4, 0.0, 0.8)}, "result", want=[0.3, 0.2, 0.4],
            blp={"data_type": "VECTOR", "factor_mode": "UNIFORM"}, blin={"fac": "Factor_Float", "a": "A_Vector", "b": "B_Vector"},
            blout={"result": "Result_Vector"}),
        one("invert", "invert", {"fac": 1.0, "color": (0.2, 0.5, 0.9)}, "color", want=[0.8, 0.5, 0.1]),
        one("invert_half", "invert", {"fac": 0.5, "color": (0.2, 0.5, 0.9)}, "color", want=[0.5, 0.5, 0.5]),
        one("hsv", "hsv", {"hue": 0.0, "saturation": 1.0, "value": 1.0, "fac": 1.0, "color": (0.8, 0.2, 0.2)}, "color", want=[0.2, 0.8, 0.8]),
        one("hsv_sat", "hsv", {"saturation": 0.0, "color": (0.8, 0.2, 0.2)}, "color"),
        one("gamma", "gamma", {"color": (0.25, 0.64, 1.0), "gamma": 2.0}, "color", want=[0.0625, 0.4096, 1.0]),
        one("bright_contrast", "brightness_contrast", {"color": (0.3, 0.5, 0.7), "bright": 0.1, "contrast": 0.5}, "color"),
        one("rgb_to_bw", "rgb_to_bw", {"color": (0.2, 0.5, 0.8)}, "val", want=0.2126 * 0.2 + 0.7152 * 0.5 + 0.0722 * 0.8),
        one("combine_rgb", "combine_color", {"r": 0.2, "g": 0.4, "b": 0.6}, "color", want=[0.2, 0.4, 0.6], blp={"mode": "RGB"},
            blin={"r": 0, "g": 1, "b": 2}),
        one("combine_hsv", "combine_color", {"color_type": "hsv", "r": 0.0, "g": 1.0, "b": 1.0}, "color", want=[1.0, 0.0, 0.0],
            blp={"mode": "HSV"}, blin={"r": 0, "g": 1, "b": 2}),
        Case("separate_g", [node("c", "color", {"value": (0.2, 0.4, 0.6)}),
                            node("n", "separate_color", {"color": "@c.color"}, blp={"mode": "RGB"}, blout={"g": "Green"})],
             "n.g", want=0.4, skip_blender=True),
        Case("combine_xyz", [node("n", "combine_xyz", {"x": 0.2, "y": 0.4, "z": 0.6})], "n.vector", want=[0.2, 0.4, 0.6], skip_blender=True),
        one("blackbody", "blackbody", {"temperature": 4000.0}, "color", blp={}),
        one("wavelength", "wavelength", {"wavelength": 550.0}, "color"),
        one("vector_rotate_z", "vector_rotate", {"rotate_type": "z_axis", "vector": (1.0, 0.0, 0.0), "angle": math.pi / 2}, "vector",
            want=[0.0, 1.0, 0.0], blp={"rotation_type": "Z_AXIS"}, blin={"vector": "Vector"}),
        one("mapping_point", "mapping", {"mapping_type": "point", "vector": (0.1, 0.2, 0.3), "location": (0.1, 0.1, 0.1),
                                         "scale": (2.0, 2.0, 2.0)}, "vector", want=[0.3, 0.5, 0.7], blp={"vector_type": "POINT"}),
        one("mapping_vector", "mapping", {"mapping_type": "vector", "vector": (0.1, 0.2, 0.3), "location": (0.1, 0.1, 0.1),
                                          "scale": (2.0, 2.0, 2.0)}, "vector", want=[0.2, 0.4, 0.6], blp={"vector_type": "VECTOR"}),
        one("color_const", "color", {"value": (0.3, 0.2, 0.9)}, "color", want=[0.3, 0.2, 0.9], skip_blender=True),
        one("value_const", "value", {"value": 0.35}, "value", want=0.35, skip_blender=True),
        Case("ramp_linear", [node("v", "value", {"value": 0.25}),
                             node("n", "rgb_ramp", {"fac": "@v.value"}, ramps={"ramp": ("linear", [(0.0, (0.0, 0.0, 0.0)), (0.5, (1.0, 0.0, 0.0)), (1.0, (1.0, 1.0, 0.0))])})],
             "n.color", want=[0.5, 0.0, 0.0], skip_blender=True),
        Case("ramp_constant", [node("v", "value", {"value": 0.6}),
                               node("n", "rgb_ramp", {"fac": "@v.value"}, ramps={"ramp": ("constant", [(0.0, (0.1, 0.1, 0.1)), (0.5, (0.9, 0.5, 0.2)), (1.0, (1.0, 1.0, 1.0))])})],
             "n.color", want=[0.9, 0.5, 0.2], skip_blender=True),
        Case("rgb_curves", [node("c", "color", {"value": (0.25, 0.5, 0.75)}),
                            node("n", "rgb_curves", {"value": "@c.color", "fac": 1.0},
                                 ramps={"curve_c": ("linear", [(0.0, 0.0), (1.0, 1.0)]), "curve_r": ("linear", [(0.0, 0.5), (1.0, 1.0)]),
                                        "curve_g": ("linear", [(0.0, 0.0), (1.0, 1.0)]), "curve_b": ("linear", [(0.0, 1.0), (1.0, 0.0)])})],
             "n.value", want=[0.625, 0.5, 0.25], skip_blender=True),
        Case("float_curve", [node("v", "value", {"value": 0.25}),
                             node("n", "float_curve", {"value": "@v.value", "fac": 1.0}, ramps={"curve": ("linear", [(0.0, 0.0), (0.5, 1.0), (1.0, 0.0)])})],
             "n.value", want=0.5, skip_blender=True),
        Case("vector_curves", [node("c", "color", {"value": (0.25, 0.5, 0.75)}),
                               node("n", "vector_curves", {"value": "@c.color", "fac": 1.0},
                                    ramps={"curve_x": ("linear", [(0.0, 0.0), (1.0, 1.0)]), "curve_y": ("linear", [(0.0, 1.0), (1.0, 0.0)]),
                                           "curve_z": ("linear", [(0.0, 0.0), (1.0, 0.5)])})],
             "n.value", want=[0.25, 0.5, 0.375], skip_blender=True),
    ]
    write_scene("M04_native_converters", cases, 8, "Native Cycles converter, colour and vector nodes on constants (emission shows the result)")


# ------------------------------------------------------------------------------------------------------------ inputs
def inputs():
    tc = lambda out, name=None: Case(name or "tc_" + out, [node("n", "texture_coordinate", {})], "n." + out)
    cases = [
        one("geo_normal", "geometry", {}, "normal", want=[0.0, 0.0, 1.0]),
        one("geo_incoming", "geometry", {}, "incoming", want=[0.0, 0.0, 1.0]),
        one("geo_backfacing", "geometry", {}, "backfacing", want=0.0),
        one("geo_position", "geometry", {}, "position"),
        tc("generated"), tc("object"), tc("UV", "tc_uv"), tc("camera"), tc("window"), tc("reflection"), tc("normal"),
        one("fresnel", "fresnel", {"IOR": 1.45}, "fac", want=0.0337 + 0.0, tol=0.06),
        one("layer_weight_facing", "layer_weight", {"blend": 0.5}, "facing"),
        one("layer_weight_fresnel", "layer_weight", {"blend": 0.5}, "fresnel"),
        one("light_path_camera", "light_path", {}, "is_camera_ray", want=1.0),
        one("light_path_shadow", "light_path", {}, "is_shadow_ray", want=0.0),
        one("light_path_depth", "light_path", {}, "ray_depth", want=0.0),
        one("object_location", "object_info", {}, "location"),
        one("camera_depth", "camera_info", {}, "view_z_depth", want=20.0),
        one("ao", "ambient_occlusion", {"color": (0.9, 0.5, 0.2), "distance": 1.0, "samples": 8}, "color", want=[0.9, 0.5, 0.2],
            blp={"samples": 8}),
        one("attr_height", "attribute", {"attribute": "height"}, "fac", blp={"attribute_name": "height", "attribute_type": "GEOMETRY"}),
        one("attr_color", "attribute", {"attribute": "displayColor"}, "color", blp={"attribute_name": "displayColor", "attribute_type": "GEOMETRY"}),
        one("uvmap", "uvmap", {"attribute": "st"}, "UV", blp={"uv_map": "st"}),
        one("vertex_color", "vertex_color", {"layer_name": "displayColor"}, "color", blp={"layer_name": "displayColor"}),
        one("tangent_radial", "tangent", {"axis": "z"}, "tangent", blp={"direction_type": "RADIAL", "axis": "Z"}),
        one("wireframe", "wireframe", {"size": 0.02}, "fac", blp={}),
        one("bevel", "bevel", {"radius": 0.05, "samples": 4}, "bevel", want=[0.0, 0.0, 1.0], blp={"samples": 4}),
    ]
    write_scene("M04_native_inputs", cases, 8, "Native Cycles input nodes (geometry, coordinates, light path, attributes) on a flat quad")


# ------------------------------------------------------------------------------------------------------------- shaders
def shaders():
    cases = []

    def shader(name, ntype, inputs, want=None, blp=None, tol=0.05, **kw):
        cases.append(one(name, ntype, inputs, "BSDF", want=want, blp=blp, tol=tol, kind="surface",
                         backdrop=ntype in ("transparent_bsdf", "holdout") or kw.pop("backdrop", False), **kw))

    W = (0.8, 0.4, 0.2)
    shader("diffuse", "diffuse_bsdf", {"color": W, "roughness": 0.0}, want=list(W))
    shader("diffuse_rough", "diffuse_bsdf", {"color": W, "roughness": 0.8}, blp={})
    shader("translucent", "translucent_bsdf", {"color": W}, want=list(W))
    shader("transparent", "transparent_bsdf", {"color": (1.0, 1.0, 1.0)}, want=[1.0, 1.0, 1.0])
    shader("transparent_tint", "transparent_bsdf", {"color": (0.5, 0.25, 1.0)}, want=[0.5, 0.25, 1.0])
    shader("glossy_ggx", "glossy_bsdf", {"color": W, "roughness": 0.3}, blp={"distribution": "GGX"})
    shader("glossy_beckmann", "glossy_bsdf", {"color": W, "roughness": 0.3, "distribution": "beckmann"}, blp={"distribution": "BECKMANN"})
    shader("glossy_mirror", "glossy_bsdf", {"color": W, "roughness": 0.0, "distribution": "ggx"}, want=list(W), blp={"distribution": "GGX"})
    shader("glossy_aniso", "glossy_bsdf", {"color": W, "roughness": 0.4, "anisotropy": 0.6, "distribution": "multi_ggx"},
           blp={"distribution": "MULTI_GGX"}, tol=0.08)
    shader("glass", "glass_bsdf", {"color": (1.0, 1.0, 1.0), "roughness": 0.0, "IOR": 1.45, "distribution": "ggx"}, blp={"distribution": "GGX"})
    shader("glass_tint", "glass_bsdf", {"color": W, "roughness": 0.2, "IOR": 1.6, "distribution": "multi_ggx"}, blp={"distribution": "MULTI_GGX"}, tol=0.08)
    shader("refraction", "refraction_bsdf", {"color": W, "roughness": 0.1, "IOR": 1.33, "distribution": "ggx"}, blp={"distribution": "GGX"})
    shader("sheen", "sheen_bsdf", {"color": W, "roughness": 0.5}, blp={"distribution": "ASHIKHMIN"})
    shader("toon_diffuse", "toon_bsdf", {"color": W, "size": 0.6, "smooth": 0.2}, blp={"component": "DIFFUSE"}, tol=0.08)
    shader("toon_glossy", "toon_bsdf", {"color": W, "size": 0.6, "smooth": 0.2, "component": "glossy"}, blp={"component": "GLOSSY"}, tol=0.08)
    shader("subsurface", "subsurface_scattering", {"color": W, "scale": 0.05, "radius": (1.0, 0.5, 0.25), "method": "random_walk"},
           blp={"falloff": "RANDOM_WALK"}, tol=0.08, skip_blender=False)
    cases[-1].out = "n.BSSRDF"
    shader("hair", "hair_bsdf", {"color": W, "roughness_u": 0.2, "roughness_v": 0.2, "component": "reflection"}, blp={"component": "Reflection"}, tol=0.12)
    shader("holdout", "holdout", {}, want=[0.0, 0.0, 0.0])
    cases[-1].out = "n.holdout"
    # Principled BSDF
    # (the core's default specular level is 0, Blender's UI default 0.5, and the core's thin film IOR 1.3 against 1.33: explicit)
    pb = lambda name, inputs, want=None, tol=0.06, blp=None, **kw: shader(
        name, "principled_bsdf", {"specular_ior_level": 0.5, "thin_film_ior": 1.33, **inputs}, want=want, tol=tol, blp=blp, **kw)
    pb("pb_default", {"base_color": W})
    pb("pb_rough", {"base_color": W, "roughness": 1.0, "specular_ior_level": 0.0}, want=list(W))
    pb("pb_metal", {"base_color": W, "metallic": 1.0, "roughness": 0.3})
    pb("pb_metal_sharp", {"base_color": W, "metallic": 1.0, "roughness": 0.0})
    pb("pb_glass", {"base_color": (1.0, 1.0, 1.0), "transmission_weight": 1.0, "roughness": 0.0, "ior": 1.45})
    pb("pb_transmission_rough", {"base_color": W, "transmission_weight": 1.0, "roughness": 0.4})
    pb("pb_coat", {"base_color": W, "coat_weight": 1.0, "coat_roughness": 0.1, "roughness": 0.8})
    pb("pb_sheen", {"base_color": W, "sheen_weight": 1.0, "sheen_roughness": 0.4, "sheen_tint": (0.9, 0.7, 0.5), "roughness": 1.0})
    pb("pb_subsurface", {"base_color": W, "subsurface_weight": 1.0, "subsurface_scale": 0.05, "subsurface_radius": (1.0, 0.5, 0.25)},
       tol=0.10)
    pb("pb_aniso", {"base_color": W, "metallic": 1.0, "roughness": 0.4, "anisotropic": 0.7}, tol=0.10)
    pb("pb_alpha", {"base_color": W, "alpha": 0.5, "roughness": 1.0, "specular_ior_level": 0.0}, want=[0.5 * 0.8 + 0.5, 0.5 * 0.4 + 0.5, 0.5 * 0.2 + 0.5],
       backdrop=True)
    pb("pb_emission", {"base_color": (0.0, 0.0, 0.0), "emission_color": (0.2, 0.5, 0.8), "emission_strength": 2.0, "specular_ior_level": 0.0},
       want=[0.4, 1.0, 1.6])
    pb("pb_diffuse_roughness", {"base_color": W, "diffuse_roughness": 0.8, "specular_ior_level": 0.0}, tol=0.08)
    pb("pb_thin_film", {"base_color": W, "metallic": 0.0, "roughness": 0.05, "specular_ior_level": 1.0, "thin_film_thickness": 400.0, "thin_film_ior": 1.4}, tol=0.15)
    write_scene("M04_native_shaders", cases, 8, "Native Cycles shader nodes on a flat quad under a uniform dome of 1; compared with Blender", dome=1.0)


# ------------------------------------------------------------------------------------------------------------- volumes
def volume():
    cases = []

    def vol(name, ntype, inputs, want=None, tol=0.06):
        cases.append(Case(name, [node("n", ntype, inputs)], "n.volume", kind="volume", want=want, tol=tol, mesh=box_mesh, backdrop=True))

    vol("absorption", "absorption_volume", {"color": (0.2, 0.5, 0.8), "density": 1.0},
        want=[math.exp(-0.8 * 1.6), math.exp(-0.5 * 1.6), math.exp(-0.2 * 1.6)])
    vol("scatter", "scatter_volume", {"color": (0.9, 0.9, 0.9), "density": 1.0}, tol=0.10)
    vol("scatter_aniso", "scatter_volume", {"color": (0.9, 0.6, 0.3), "density": 2.0, "anisotropy": 0.6}, tol=0.12)
    vol("principled_density", "principled_volume", {"density": 1.0, "color": (0.8, 0.8, 0.8), "absorption_color": (0.8, 0.4, 0.2)}, tol=0.12)
    vol("principled_emission", "principled_volume", {"density": 0.0, "emission_strength": 1.0, "emission_color": (0.2, 0.5, 0.8)}, tol=0.10)
    cases.append(Case("emission_volume", [node("n", "emission", {"color": (0.2, 0.5, 0.8), "strength": 1.0})], "n.emission", kind="volume",
                      mesh=box_mesh, tol=0.10, backdrop=True))
    write_scene("M04_native_volume", cases, 3, "Native Cycles volume closures on a box under a uniform dome of 1 (a volume-only material)", dome=1.0)


# ------------------------------------------------------------------------------------------------------------- normals
def normals():
    attr = node("h", "attribute", {"attribute": "height"}, blp={"attribute_name": "height", "attribute_type": "GEOMETRY"})
    cases = [
        Case("bump_height", [attr, node("b", "bump", {"height": "@h.fac", "strength": 1.0, "distance": 1.0}, blp={"invert": False}, blin={"height": "Height"}),
                             node("n", "layer_weight", {"blend": 0.5, "normal": "@b.normal"})], "n.facing"),
        Case("bump_strong", [attr, node("b", "bump", {"height": "@h.fac", "strength": 1.0, "distance": 4.0}, blp={"invert": False}),
                             node("n", "layer_weight", {"blend": 0.5, "normal": "@b.normal"})], "n.facing"),
        Case("bump_invert", [attr, node("b", "bump", {"height": "@h.fac", "strength": 0.8, "distance": 2.0, "invert": True}, blp={"invert": True}),
                             node("n", "layer_weight", {"blend": 0.5, "normal": "@b.normal"})], "n.facing"),
        Case("bump_position", [node("g", "geometry", {}), node("sx", "separate_xyz", {"vector": "@g.position"}),
                               node("b", "bump", {"height": "@sx.x", "strength": 1.0, "distance": 1.0}, blp={"invert": False}),
                               node("n", "layer_weight", {"blend": 0.5, "normal": "@b.normal"})], "n.facing"),
        Case("bump_vector", [attr, node("b", "bump", {"height": "@h.fac", "strength": 1.0, "distance": 1.0}, blp={"invert": False})], "b.normal"),
        Case("bump_fresnel", [attr, node("b", "bump", {"height": "@h.fac", "strength": 1.0, "distance": 1.0}, blp={"invert": False}),
                              node("n", "fresnel", {"IOR": 1.45, "normal": "@b.normal"})], "n.fac", tol=0.08),
        Case("bump_dot", [attr, node("b", "bump", {"height": "@h.fac", "strength": 1.0, "distance": 1.0}, blp={"invert": False}),
                          node("n", "vector_math", {"math_type": "dot_product", "vector1": "@b.normal", "vector2": (0.0, 0.0, 1.0)},
                               blp={"operation": "DOT_PRODUCT"}, blin={"vector1": 0, "vector2": 1})], "n.value", want=0.923),
        Case("lw_const", [node("c", "combine_xyz", {"x": 0.6, "y": 0.0, "z": 0.8}, blout={"vector": "Vector"}),
                          node("n", "layer_weight", {"blend": 0.5, "normal": "@c.vector"})], "n.facing", want=0.2, skip_blender=True),
        Case("lw_const_fresnel", [node("c", "combine_xyz", {"x": 0.6, "y": 0.0, "z": 0.8}, blout={"vector": "Vector"}),
                          node("n", "layer_weight", {"blend": 0.5, "normal": "@c.vector"})], "n.fresnel", want=0.1157, skip_blender=True),
        Case("bump_noise", [node("t", "noise_texture", {"scale": 5.0}, blp={"noise_dimensions": "3D", "noise_type": "FBM"}),
                            node("b", "bump", {"height": "@t.fac", "strength": 1.0, "distance": 1.0}, blp={"invert": False}),
                            node("n", "layer_weight", {"blend": 0.5, "normal": "@b.normal"})], "n.facing"),
        Case("normal_map_tangent", [node("c", "color", {"value": (0.8, 0.5, 0.7)}),
                                    node("m", "normal_map", {"color": "@c.color", "strength": 1.0, "space": "tangent", "attribute": "st"},
                                         blp={"space": "TANGENT", "uv_map": "st"}),
                                    node("n", "layer_weight", {"blend": 0.5, "normal": "@m.normal"})], "n.facing", want=0.4453, skip_blender=True),
        Case("normal_map_object", [node("c", "color", {"value": (0.8, 0.5, 0.7)}),
                                   node("m", "normal_map", {"color": "@c.color", "strength": 1.0, "space": "object"}, blp={"space": "OBJECT"}),
                                   node("n", "layer_weight", {"blend": 0.5, "normal": "@m.normal"})], "n.facing", want=0.4453, skip_blender=True),
    ]
    # the colour node has no Blender counterpart with a settable value in the generic builder: references for the normal maps are skipped
    write_scene("M04_native_normals", cases, 5, "Native Cycles Bump and Normal Map nodes: the Layer Weight facing shows the perturbed normal")


def misc():
    from PIL import Image
    d = os.path.join(ROOT, "tests", "scenes", "M04_native_misc")
    os.makedirs(d, exist_ok=True)
    ies = ["IESNA:LM-63-1995", "[TEST] native", "TILT=NONE", "1 1000 1 5 1 1 2 0 0 0", "1 1 0",
           "0 45 90 135 180", "0", "1000 800 500 200 100"]
    open(os.path.join(d, "native.ies"), "w").write("\n".join(ies) + "\n")
    env = Image.new("RGB", (8, 4))
    for y in range(4):
        for x in range(8):
            env.putpixel((x, y), (32 * x + 16, 60 * y + 20, 90))
    env.save(os.path.join(d, "env.png"))
    N_ = (0.0, 0.0, 1.0)
    cases = [
        one("sky", "sky_texture", {"vector": "@g.normal"} if False else {}, "color", bounds=(0.0, 50.0), skip_blender=True),
        one("light_falloff", "light_falloff", {"strength": 3.0, "smooth": 0.0}, "quadratic", want=3.0),
        one("hair_info", "hair_info", {}, "is_strand", want=0.0),
        one("particle_info", "particle_info", {}, "index", want=0.0),
        one("point_info", "point_info", {}, "radius", want=0.0, skip_blender=True),
        one("volume_info", "volume_info", {}, "density", want=0.0, skip_blender=True),
        Case("vector_transform", [node("g", "geometry", {}),
                                  node("n", "vector_transform", {"vector": "@g.normal", "transform_type": "normal", "convert_from": "world", "convert_to": "object"},
                                       blp={"vector_type": "NORMAL", "convert_from": "WORLD", "convert_to": "OBJECT"})], "n.vector", want=[0.0, 0.0, 1.0]),
        Case("set_normal", [node("n", "set_normal", {"direction": (0.0, 0.6, 0.8)})], "n.normal", want=[0.0, 0.6, 0.8], skip_blender=True),
        Case("tangent_uv", [node("n", "tangent", {"direction_type": "uv_map", "attribute": "st"}, blp={"direction_type": "UV_MAP", "uv_map": "st"})],
             "n.tangent", want=[1.0, 0.0, 0.0]),
        Case("env_texture", [node("g", "geometry", {}),
                             node("n", "environment_texture", {"filename": "env.png", "vector": "@g.normal", "interpolation": "closest"},
                                  blp={"image_path": "env.png", "interpolation": "Closest"})], "n.color", bounds=(0.0, 1.0), skip_blender=True),
        Case("ies", [node("g", "combine_xyz", {"x": 0.0, "y": 0.0, "z": -1.0}, blout={"vector": "Vector"}), node("n", "ies_light", {"filename": "native.ies", "vector": "@g.vector", "strength": 1.0},
                                                      blp={"mode": "EXTERNAL", "filepath": "native.ies"})], "n.fac", tol=0.15, bounds=(0.01, 1000.0)),
        Case("ies_inline", [node("g", "combine_xyz", {"x": 0.0, "y": 0.0, "z": -1.0}), node("n", "ies_light", {"ies": "IESNA:LM-63-1995\n[TEST]\nTILT=NONE\n1 1000 1 5 1 1 2 0 0 0\n1 1 0\n0 45 90 135 180\n0\n1000 800 500 200 100\n",
                                                                           "vector": "@g.vector", "strength": 1.0})], "n.fac", bounds=(0.01, 1000.0), skip_blender=True),
        one("metallic_bsdf", "metallic_bsdf", {"color": (0.8, 0.4, 0.2), "roughness": 0.3}, "BSDF", kind="surface", bounds=(0.05, 1.5), skip_blender=True),
        one("principled_hair", "principled_hair_bsdf", {"color": (0.4, 0.2, 0.1), "roughness": 0.3}, "BSDF", kind="surface", bounds=(0.0, 1.5),
            skip_blender=True),
        one("ray_portal", "ray_portal_bsdf", {"color": (1.0, 1.0, 1.0)}, "BSDF", kind="surface", bounds=(0.0, 1.5), skip_blender=True),
    ]
    # holdout / background are covered elsewhere; displacement nodes have their own scene of terminals
    write_scene("M04_native_misc", cases, 4, "Native Cycles nodes that need files or have no counterpart to compare: smoke checks with analytic bounds",
                dome=1.0)


# ---------------------------------------------------------------------------------------------------------------- phong
SUN_ANGLE, SUN_INTENSITY, PHONG_DOME = 40.0, 10000.0, 0.3
# Irradiance of the sun on a surface facing it (a white diffuse reads E / pi): 0.6708 for an intensity of 10000 and UsdLux's default angle of
# 0.53 degrees, measured with Karma 22 (a diffuse of 0.4 and the sun from the camera: 0.0854); it goes with the square of the angle (0.5 here)
SUN_E = 0.6708 * SUN_INTENSITY / 10000.0 * (0.5 / 0.53) ** 2


def tilted_quad(deg):
    """A quad turned `deg` degrees about Y (the camera looks down -Z, the sun comes from SUN_ANGLE in the XZ plane), wide enough that
    the 20 px region of the check stays on it whatever the angle."""
    half = max(0.9, 0.7 / math.cos(math.radians(deg)))

    def mesh(case, cx, cy):
        return (f'    def Mesh "q_{case.name}" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {{\n'
                "        int[] faceVertexCounts = [4]\n        int[] faceVertexIndices = [0, 1, 2, 3]\n"
                f"        point3f[] points = [({-half:.4f}, -0.9, 0), ({half:.4f}, -0.9, 0), ({half:.4f}, 0.9, 0), ({-half:.4f}, 0.9, 0)]\n"
                '        uniform token subdivisionScheme = "none"\n'
                f"        rel material:binding = </World/Materials/{case.name}>\n"
                f"        double3 xformOp:translate = ({cx}, {cy}, 0)\n        double3 xformOp:rotateXYZ = (0, {deg}, 0)\n"
                '        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]\n    }\n')
    return mesh


def phong_radiance(color, n, c, tilt, sun=SUN_ANGLE, dome=PHONG_DOME, E=SUN_E):
    """Radiance towards a camera on +Z of a Phong BSDF (exponent n, cosine c) on a quad turned `tilt` degrees about Y, lit by
    a dome of radiance `dome` and a sun of irradiance E from `sun` degrees: the BSDF written out (see patches/cycles/0020), the
    dome integrated over the hemisphere with a fine grid."""
    import numpy as np
    t, a = math.radians(tilt), math.radians(sun)
    N = np.array([math.sin(t), 0.0, math.cos(t)])
    wi = np.array([0.0, 0.0, 1.0])
    R = 2 * (N @ wi) * N - wi

    def f(wo):  # BSDF times the cosine of wo, Cycles' convention
        cNO, cRO = float(N @ wo), float(R @ wo)
        if cNO <= 0 or cRO <= 0 or N @ wi <= 0:
            return 0.0
        return (n + 1 + c) / (2 * math.pi) * cRO ** n * ((1 - c) + c * cNO)

    sun_term = E * f(np.array([math.sin(a), 0.0, math.cos(a)]))
    # dome: midpoint rule in the frame of N (cos-weighted grid would not help a narrow lobe: use a fine one)
    nt, npx = 900, 720
    th = (np.arange(nt) + 0.5) / nt * (math.pi / 2)
    ph = (np.arange(npx) + 0.5) / npx * 2 * math.pi
    T = np.cross(N, [0, 1, 0]); T /= np.linalg.norm(T)
    B = np.cross(N, T)
    s_, c_ = np.sin(th)[:, None], np.cos(th)[:, None]
    wo = (s_ * np.cos(ph)[None, :])[..., None] * T + (s_ * np.sin(ph)[None, :])[..., None] * B + c_[..., None] * N
    cNO = c_ * np.ones((1, npx))
    cRO = wo @ R
    lobe = np.where(cRO > 0, np.abs(cRO) ** n, 0.0) * (n + 1 + c) / (2 * math.pi) * ((1 - c) + c * cNO)
    dome_term = dome * float((lobe * s_).sum() * (math.pi / 2 / nt) * (2 * math.pi / npx)) if N @ wi > 0 else 0.0
    return [v * (sun_term + dome_term) for v in color]


def phong():
    W = (0.8, 0.4, 0.2)
    cases = []

    def case(name, n, c, tilt, color=(1.0, 1.0, 1.0), **kw):
        want = phong_radiance(color, n, c, tilt)
        cases.append(Case(name, [node("n", "phong_bsdf", {"color": color, "exponent": n, "cosine": c})], "n.BSDF", want=want,
                          kind="surface", dome=PHONG_DOME, mesh=tilted_quad(tilt), skip_blender=True, **kw))

    # The lobe of Karma's default surface (n 5, no cosine; its colour is 1 / 30, here 1 to read well above the check's noise floor):
    # the sun's mirror direction crosses the camera at 20 degrees, so the quads at 0, 10, 20, 30 and 40 degrees see the lobe at 40,
    # 20, 0, 20 and 40 degrees from its axis
    for t in (0, 10, 20, 30, 40):
        case(f"n5_cos0_t{t}", 5.0, 0.0, t, tol=0.04)
    for t in (0, 20, 60):
        case(f"cos0_n30_t{t}", 30.0, 0.0, t, tol=0.04)
    for t in (0, 20, 40):
        case(f"cos1_n30_t{t}", 30.0, 1.0, t, tol=0.04)
    case("cos1_n6", 6.0, 1.0, 10, tol=0.04)
    case("cos1_n200_peak", 200.0, 1.0, 20, tol=0.06)       # a narrow lobe lit by the sun right on its axis
    case("cos1_n200_off", 200.0, 1.0, 0, tol=0.06)         # same lobe, the sun far outside it: only the dome
    case("cos1_n0", 0.0, 1.0, 0, tol=0.04)
    case("cos_half_n12", 12.0, 0.5, 15, tol=0.04)
    case("tint", 12.0, 1.0, 20, color=W, tol=0.04)
    case("n5_cos0_t60", 5.0, 0.0, 60, tol=0.05)             # the lobe's axis 60 degrees from the normal: the dome sees it clipped by the horizon
    # one column: the sun and the lobes lie in the XZ plane, so the quads (stacked along Y) neither shade nor see each other
    write_scene("M04_native_phong", cases, 1, "Phong BSDF (Cycles patch 0020): exponent, colour and the cosine option, analytic values.\n"
                f"Quads turned 0 to 60 degrees about Y under a dome of {PHONG_DOME} and a sun from {SUN_ANGLE:g} degrees; the camera looks down -Z.",
                dome=PHONG_DOME, light=(SUN_INTENSITY, (0, SUN_ANGLE, 0)), osl=True, gpu=True)


GROUPS = {"closures": closures, "textures": textures, "converters": converters, "inputs": inputs, "shaders": shaders,
          "volume": volume, "normals": normals, "misc": misc, "phong": phong}


def render_blender(scene):
    d = os.path.join(ROOT, "tests", "scenes", "M04_native_" + scene)
    out = os.path.join(ROOT, "tests", "out", "blender")
    os.makedirs(out, exist_ok=True)
    res = os.path.join(out, scene + ".json")
    cmd = ["nice", "-n", "19", "blender", "-b", "--python", os.path.join(ROOT, "tools", "blender_native_compare.py"), "--",
           os.path.join(d, "blender_spec.json"), os.path.join(out, scene + ".exr"), res]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=d)
    for line in (r.stdout + r.stderr).split("\n"):
        if line.startswith("BLENDER-SKIP"):
            print("  ", line)
    if not os.path.exists(res):
        print(r.stdout[-3000:], r.stderr[-3000:])
        raise SystemExit(f"Blender failed on {scene}")
    values = json.load(open(res))
    exp = json.load(open(os.path.join(d, "expected.json")))
    for c in exp["cases"]:
        if c["name"] in values:
            c["blender"] = values[c["name"]]
        else:
            c.pop("blender", None)
    json.dump(exp, open(os.path.join(d, "expected.json"), "w"), indent=1)
    print(scene, "Blender references:", len(values), "of", len(exp["cases"]))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for key in args or GROUPS:
        GROUPS[key]()
        if "--blender" in sys.argv:
            render_blender(key)
