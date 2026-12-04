"""The material images of the Cycles native node help (docs/help/): what each shaderball shows.

`IMAGES` maps an image key to an `Image`: the nodes of the material (`native_scenes.N`, input values exactly as the delegate takes
them: USD `inputs:<socket>`), the output that feeds the surface / volume terminal and a title. `tools/make_cycles_help.py images`
renders them, `tools/make_cycles_help.py pages` writes the help pages, whose captions are built from the same values, so a page can
never show other parameters than its image.
"""
import native_scenes as ns

N = ns.N
HH_BALL_MAPS = "usd/assets/shaderball/maps"  # under $HFS/houdini


class Image:
    def __init__(self, key, title, nodes, out, kind="surface", note=""):
        self.key, self.title, self.nodes, self.out, self.kind, self.note = key, title, nodes, out, kind, note

    def case(self):
        return ns.Case(self.key, self.nodes, self.out, kind=self.kind)


IMAGES = {}


def add(key, title, nodes, out, kind="surface", note=""):
    assert key not in IMAGES, key
    IMAGES[key] = Image(key, title, nodes, out, kind, note)


def one(key, title, ntype, inputs, out="BSDF", kind="surface", note="", **kw):
    add(key, title, [N("n", ntype, inputs, **kw)], "n." + out, kind, note)


def tex(key, title, ntype, inputs, out="color", ramps=None, note=""):
    """A texture node feeding the Base Color of a Principled BSDF (roughness 0.4, Specular IOR Level 0.5)."""
    add(key, title, [N("tex", ntype, inputs, ramps=ramps),
                     N("n", "principled_bsdf", {"base_color": "@tex." + out, "roughness": 0.4, "specular_ior_level": 0.5})],
        "n.BSDF", note=note)


# ---------------------------------------------------------------------------------------------------- Principled BSDF
P = dict(specular_ior_level=0.5)
one("principled_plastic", "Plastic: base color, roughness 0.25", "principled_bsdf",
    dict(base_color=(0.8, 0.08, 0.04), roughness=0.25, ior=1.5, **P))
one("principled_metal", "Metal: Metallic 1", "principled_bsdf",
    dict(base_color=(1.0, 0.71, 0.29), metallic=1.0, roughness=0.25, **P))
one("principled_glass", "Glass: Transmission Weight 1, Roughness 0", "principled_bsdf",
    dict(base_color=(1.0, 1.0, 1.0), transmission_weight=1.0, roughness=0.0, ior=1.45, **P))
one("principled_subsurface", "Skin-like: Subsurface Weight 1, random walk", "principled_bsdf",
    dict(base_color=(0.9, 0.45, 0.35), roughness=0.4, subsurface_weight=1.0, subsurface_radius=(1.0, 0.2, 0.1),
         subsurface_scale=0.05, subsurface_method="random_walk", **P))
one("principled_coat", "Car paint: metallic base under a Coat", "principled_bsdf",
    dict(base_color=(0.05, 0.12, 0.6), metallic=0.6, roughness=0.45, coat_weight=1.0, coat_roughness=0.03, **P))
one("principled_sheen", "Velvet: Sheen Weight 1", "principled_bsdf",
    dict(base_color=(0.5, 0.05, 0.1), roughness=0.8, sheen_weight=1.0, sheen_roughness=0.3, sheen_tint=(1.0, 0.8, 0.9), **P))
one("principled_anisotropic", "Brushed metal: Anisotropic 0.9", "principled_bsdf",
    dict(base_color=(0.9, 0.9, 0.92), metallic=1.0, roughness=0.3, anisotropic=0.9, **P))
one("principled_emission", "Emission: color and strength", "principled_bsdf",
    dict(base_color=(0.05, 0.05, 0.05), roughness=0.5, emission_color=(1.0, 0.45, 0.1), emission_strength=1.5, **P))
one("principled_thinfilm", "Thin film: thickness 600 nm", "principled_bsdf",
    dict(base_color=(0.05, 0.05, 0.05), roughness=0.05, thin_film_thickness=600.0, thin_film_ior=1.33, **P))

# ---------------------------------------------------------------------------------------------------- other closures
one("diffuse_bsdf", "Diffuse BSDF", "diffuse_bsdf", dict(color=(0.2, 0.5, 0.8), roughness=0.0))
one("glossy_bsdf", "Glossy BSDF: Roughness 0.15", "glossy_bsdf",
    dict(color=(0.9, 0.9, 0.9), roughness=0.15, distribution="multi_ggx"))
one("glossy_bsdf_aniso", "Glossy BSDF: Anisotropy 0.8", "glossy_bsdf",
    dict(color=(0.9, 0.9, 0.9), roughness=0.3, anisotropy=0.8, distribution="multi_ggx"))
one("metallic_bsdf", "Metallic BSDF: conductor with edge tint", "metallic_bsdf",
    dict(color=(0.95, 0.64, 0.54), roughness=0.2, fresnel_type="f82", edge_tint=(0.96, 0.93, 0.89), distribution="multi_ggx"))
one("glass_bsdf", "Glass BSDF", "glass_bsdf", dict(color=(0.95, 1.0, 0.98), roughness=0.0, IOR=1.45, distribution="multi_ggx"))
one("refraction_bsdf", "Refraction BSDF", "refraction_bsdf", dict(color=(0.8, 1.0, 0.9), roughness=0.1, IOR=1.33, distribution="ggx"))
one("translucent_bsdf", "Translucent BSDF", "translucent_bsdf", dict(color=(0.8, 0.6, 0.2)))
one("transparent_bsdf", "Transparent BSDF", "transparent_bsdf", dict(color=(0.7, 0.9, 1.0)))
one("sheen_bsdf", "Sheen BSDF", "sheen_bsdf", dict(color=(0.8, 0.5, 0.9), roughness=0.4, distribution="microfiber"))
one("toon_bsdf", "Toon BSDF: diffuse", "toon_bsdf", dict(color=(0.9, 0.3, 0.1), component="diffuse", size=0.5, smooth=0.05))
one("toon_bsdf_glossy", "Toon BSDF: glossy", "toon_bsdf", dict(color=(1.0, 1.0, 1.0), component="glossy", size=0.3, smooth=0.05))
one("subsurface_scattering", "Subsurface Scattering: random walk", "subsurface_scattering",
    dict(color=(0.8, 0.4, 0.3), radius=(1.0, 0.3, 0.15), scale=0.05, method="random_walk"), out="BSSRDF")
one("principled_hair_bsdf", "Principled Hair BSDF (Chiang), on the ball's surface", "principled_hair_bsdf",
    dict(model="Chiang", parametrization="Direct coloring", color=(0.35, 0.17, 0.06), roughness=0.3, radial_roughness=0.3, coat=0.0, ior=1.55),
    note="A mesh has no strand direction: the shader gets the surface tangent, so this shows the lobes on a surface, not on hair.")
one("hair_bsdf", "Hair BSDF: reflection, on the ball's surface", "hair_bsdf",
    dict(color=(0.6, 0.35, 0.15), component="reflection", offset=0.0, roughness_u=0.1, roughness_v=0.1),
    note="A mesh has no strand direction: the shader gets the surface tangent, so this shows the lobe on a surface, not on hair.")
one("emission", "Emission", "emission", dict(color=(1.0, 0.45, 0.1), strength=1.0), out="emission")
add("mix_closure", "Mix Shader: diffuse and glass", [
    N("a", "diffuse_bsdf", dict(color=(0.8, 0.1, 0.05))), N("b", "glass_bsdf", dict(color=(1.0, 1.0, 1.0), roughness=0.0, IOR=1.45)),
    N("mix", "mix_closure", dict(fac=0.5, closure1="@a.BSDF", closure2="@b.BSDF"))], "mix.closure")
add("add_closure", "Add Shader: diffuse and emission", [
    N("a", "diffuse_bsdf", dict(color=(0.1, 0.3, 0.8))), N("b", "emission", dict(color=(1.0, 0.5, 0.1), strength=0.4)),
    N("add", "add_closure", dict(closure1="@a.BSDF", closure2="@b.emission"))], "add.closure")

# ---------------------------------------------------------------------------------------------------- volumes
one("absorption_volume", "Volume Absorption", "absorption_volume", dict(color=(0.1, 0.6, 0.9), density=25.0), out="volume", kind="volume")
one("scatter_volume", "Volume Scatter", "scatter_volume", dict(color=(0.9, 0.9, 0.9), density=70.0, anisotropy=0.0), out="volume", kind="volume")
one("scatter_volume_aniso", "Volume Scatter: Anisotropy 0.7", "scatter_volume", dict(color=(0.9, 0.55, 0.3), density=70.0, anisotropy=0.7),
    out="volume", kind="volume")
one("principled_volume", "Principled Volume: density and absorption", "principled_volume",
    dict(color=(0.8, 0.8, 0.8), density=50.0, absorption_color=(0.9, 0.5, 0.2), anisotropy=0.0), out="volume", kind="volume")
one("principled_volume_fire", "Principled Volume: blackbody emission", "principled_volume",
    dict(density=12.0, color=(0.2, 0.2, 0.2), emission_strength=0.0, blackbody_intensity=3.0, blackbody_tint=(1.0, 1.0, 1.0), temperature=1800.0),
    out="volume", kind="volume")
one("emission_volume", "Emission with the Volume signature", "emission", dict(color=(0.2, 0.5, 0.8), strength=6.0), out="emission", kind="volume")

# ---------------------------------------------------------------------------------------------------- textures
tex("checker_texture", "Checker Texture", "checker_texture", dict(scale=8.0, color1=(0.8, 0.8, 0.8), color2=(0.1, 0.1, 0.1)))
tex("brick_texture", "Brick Texture", "brick_texture", dict(scale=6.0, color1=(0.6, 0.2, 0.1), color2=(0.4, 0.12, 0.06), mortar=(0.7, 0.7, 0.65),
                                                           mortar_size=0.02, mortar_smooth=0.1, bias=0.0, brick_width=0.5, row_height=0.25))
tex("noise_texture", "Noise Texture", "noise_texture", dict(dimensions="3D", type="fBM", scale=6.0, detail=4.0, roughness=0.5, lacunarity=2.0))
tex("voronoi_texture", "Voronoi Texture", "voronoi_texture", dict(dimensions="3D", feature="f1", metric="euclidean", scale=8.0, randomness=1.0))
tex("voronoi_edge", "Voronoi Texture: Distance To Edge", "voronoi_texture",
    dict(dimensions="3D", feature="distance_to_edge", scale=8.0, randomness=1.0), out="distance")
tex("wave_texture", "Wave Texture: bands", "wave_texture", dict(wave_type="bands", bands_direction="diagonal", profile="sine", scale=5.0, distortion=4.0,
                                                               detail=2.0, detail_scale=1.0, detail_roughness=0.5, phase=0.0))
tex("magic_texture", "Magic Texture", "magic_texture", dict(depth=3, scale=4.0, distortion=1.5))
tex("gradient_texture", "Gradient Texture: radial", "gradient_texture", dict(gradient_type="radial"))
tex("gabor_texture", "Gabor Texture: 3D", "gabor_texture", dict(type="3D", scale=8.0, frequency=2.0, anisotropy=1.0), out="value")
add("white_noise_texture", "White Noise Texture: one random color per cell", [
    N("tc", "texture_coordinate", {}),
    N("map", "mapping", dict(mapping_type="point", vector="@tc.generated", scale=(24.0, 24.0, 24.0))),
    N("cell", "vector_math", dict(math_type="floor", vector1="@map.vector")),
    N("tex", "white_noise_texture", dict(dimensions="3D", vector="@cell.vector")),
    N("n", "principled_bsdf", dict(base_color="@tex.color", roughness=0.4, specular_ior_level=0.5))], "n.BSDF",
    note="The white noise of a coordinate is different at every point, so the picture feeds it the coordinate rounded down to a cell: Mapping (scale 24), then Vector Math `floor`.")
add("image_texture", "Image Texture through a UV Map node", [
    N("uv", "uvmap", dict(attribute="st")),
    N("tex", "image_texture", dict(filename="$HFS/houdini/" + HH_BALL_MAPS + "/graphics.exr", interpolation="linear", extension="periodic", vector="@uv.UV")),
    N("n", "principled_bsdf", dict(base_color="@tex.color", roughness=0.4, specular_ior_level=0.5))], "n.BSDF",
    note="`graphics.exr` of the shaderball asset.")
add("rgb_ramp", "Color Ramp on a Noise Texture", [
    N("noise", "noise_texture", dict(dimensions="3D", scale=4.0, detail=3.0, roughness=0.5)),
    N("ramp", "rgb_ramp", dict(fac="@noise.fac", interpolate=True), ramps={"ramp": ("linear", [(0.0, (0.02, 0.05, 0.3)), (0.5, (0.9, 0.3, 0.1)), (1.0, (1.0, 0.9, 0.5))])}),
    N("n", "principled_bsdf", dict(base_color="@ramp.color", roughness=0.4, specular_ior_level=0.5))], "n.BSDF")
add("mapping", "Mapping rotates and scales the Checker's coordinates", [
    N("tc", "texture_coordinate", {}),
    N("map", "mapping", dict(mapping_type="point", vector="@tc.generated", location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.7854), scale=(4.0, 4.0, 4.0))),
    N("tex", "checker_texture", dict(vector="@map.vector", scale=1.0, color1=(0.8, 0.8, 0.8), color2=(0.1, 0.1, 0.1))),
    N("n", "principled_bsdf", dict(base_color="@tex.color", roughness=0.4, specular_ior_level=0.5))], "n.BSDF")
add("map_range", "Map Range turns a Noise into a mask", [
    N("noise", "noise_texture", dict(dimensions="3D", scale=5.0, detail=2.0, roughness=0.5)),
    N("rng", "map_range", dict(range_type="smoothstep", value="@noise.fac", from_min=0.45, from_max=0.55, to_min=0.0, to_max=1.0)),
    N("n", "principled_bsdf", dict(base_color="@rng.result", roughness=0.4, specular_ior_level=0.5))], "n.BSDF")
add("mix_color", "Mix Color multiplies a Checker by a Gradient", [
    N("chk", "checker_texture", dict(scale=8.0, color1=(1.0, 1.0, 1.0), color2=(0.2, 0.2, 0.2))),
    N("grad", "rgb_ramp", dict(fac="@chk.fac"), ramps={"ramp": ("linear", [(0.0, (0.9, 0.1, 0.05)), (1.0, (0.1, 0.3, 0.9))])}),
    N("mix", "mix_color", dict(blend_type="multiply", fac=1.0, a="@chk.color", b="@grad.color")),
    N("n", "principled_bsdf", dict(base_color="@mix.result", roughness=0.4, specular_ior_level=0.5))], "n.BSDF")
add("hsv", "Hue/Saturation/Value shifts the hue of a colored Noise", [
    N("noise", "noise_texture", dict(dimensions="3D", scale=4.0, detail=3.0, roughness=0.5)),
    N("ramp", "rgb_ramp", dict(fac="@noise.fac", interpolate=True), ramps={"ramp": ("linear", [(0.0, (0.02, 0.05, 0.3)), (0.5, (0.9, 0.3, 0.1)), (1.0, (1.0, 0.9, 0.5))])}),
    N("hsv", "hsv", dict(hue=0.8, saturation=1.2, value=1.0, fac=1.0, color="@ramp.color")),
    N("n", "principled_bsdf", dict(base_color="@hsv.color", roughness=0.4, specular_ior_level=0.5))], "n.BSDF",
    note="The same Noise and Color Ramp as the Color Ramp picture, shifted by Hue 0.8.")

# ---------------------------------------------------------------------------------------------------- inputs, vectors
add("bump", "Bump from a Noise Texture", [
    N("noise", "noise_texture", dict(dimensions="3D", scale=30.0, detail=3.0, roughness=0.6)),
    N("bump", "bump", dict(height="@noise.fac", strength=1.0, distance=0.01, invert=False)),
    N("n", "principled_bsdf", dict(base_color=(0.6, 0.5, 0.4), roughness=0.35, normal="@bump.normal", specular_ior_level=0.5))], "n.BSDF")
add("fresnel", "Fresnel mixes two closures", [
    N("fr", "fresnel", dict(IOR=1.45)),
    N("a", "diffuse_bsdf", dict(color=(0.05, 0.1, 0.4))), N("b", "glossy_bsdf", dict(color=(1.0, 1.0, 1.0), roughness=0.02)),
    N("mix", "mix_closure", dict(fac="@fr.fac", closure1="@a.BSDF", closure2="@b.BSDF"))], "mix.closure")
add("layer_weight", "Layer Weight Facing mixes two colors", [
    N("lw", "layer_weight", dict(blend=0.5)),
    N("a", "diffuse_bsdf", dict(color=(0.05, 0.1, 0.4))), N("b", "diffuse_bsdf", dict(color=(1.0, 0.6, 0.1))),
    N("mix", "mix_closure", dict(fac="@lw.facing", closure1="@a.BSDF", closure2="@b.BSDF"))], "mix.closure")
add("texture_coordinate", "Texture Coordinate Generated shown through an Emission", [
    N("tc", "texture_coordinate", {}), N("e", "emission", dict(color="@tc.generated", strength=1.0))], "e.emission")
add("uvmap", "UV Map shown through an Emission", [
    N("uv", "uvmap", dict(attribute="st")), N("e", "emission", dict(color="@uv.UV", strength=1.0))], "e.emission")
add("geometry_normal", "Geometry Normal shown through an Emission", [
    N("g", "geometry", {}), N("e", "emission", dict(color="@g.normal", strength=1.0))], "e.emission")
