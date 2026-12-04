"""The words of the Cycles native node help (docs/help/): what every node does and what each of its parameters means.

Used by tools/make_cycles_help_pages.py, which adds everything that comes from data (labels, defaults, menus, folders, the
images and their captions). Meanings follow Cycles 4.4.0 (src/scene/shader_nodes.cpp, the core the delegate links); where the
delegate adds something (Generated coordinates, color space menu, ramps) the text says so. Nothing here is a claim about
Karma that docs/karma_parity.md does not make.
"""

# --------------------------------------------------------------------------------------------------- common sockets
COMMON = {
    "normal": "Normal the shader shades with. Not wired: the interpolated surface normal. Wire a [Bump|Node:vop/cycles_bump] or [Normal Map|Node:vop/cycles_normal_map] node here.",
    "tangent": "Direction of the anisotropy. Not wired: the surface's default tangent (what the [Geometry|Node:vop/cycles_geometry] node's Tangent output gives).",
    "vector": "Texture coordinate to evaluate at. Not wired: the mesh's *Generated* coordinate (0 to 1 across its bounding box). Wire a [Texture Coordinate|Node:vop/cycles_texture_coordinate], [UV Map|Node:vop/cycles_uvmap] or [Mapping|Node:vop/cycles_mapping] node to change it.",
    "scale": "Scale of the coordinate: higher values give smaller features.",
    "fac": "Blend factor, from 0 to 1.",
    "color": "Color.",
    "roughness": "Roughness of the lobe: 0 is a perfect mirror, 1 is fully rough.",
    "density": "Density of the volume: how fast light is absorbed or scattered per unit of distance.",
    "distribution": "Microfacet distribution of the lobe.",
    "filename": "Image file. UDIM patterns (`<UDIM>`) are found next to the file name.",
    "colorspace": "Color space of the file: `auto` (the file's own), `raw` (no conversion), `sRGB`, or the name of an OCIO color space.",
    "alpha_type": "How the alpha of the file is treated.",
    "interpolation": "Interpolation used to look up pixels.",
    "signature": "Surface or volume: picks the type of the closure and with it the terminal the node feeds (Surface or Volume output of the material).",
}

# --------------------------------------------------------------------------------------------------- nodes
# node -> dict(summary, body, params {socket: text}, outputs {name: text}, karma, tips, images [keys of cycles_help_spec], related [nodes])
T = {}


def node(name, summary, body="", params=None, outputs=None, karma="", tips=(), images=(), related=()):
    assert name not in T, name
    T[name] = dict(summary=summary, body=body.strip(), params=params or {}, outputs=outputs or {}, karma=karma.strip(), tips=list(tips),
                   images=list(images), related=list(related))


# ===================================================================================================== shaders
node("principled_bsdf",
     "Cycles' all-purpose physically based surface shader: diffuse, metal, glass, subsurface, sheen, coat and emission in one node.",
     """
The Principled BSDF layers a diffuse base, a specular reflection, optional transmission, subsurface scattering, a sheen layer, a clear coat and
emission. It is the node to start from for almost every surface: set *Base Color* and *Roughness*, then raise *Metallic*, *Transmission Weight*,
*Subsurface Weight* or *Coat Weight* for metals, glass, skin or car paint.

The three weights that change what the base is, in the order Cycles applies them: *Metallic* replaces the dielectric (non-metal) base by a conductor
colored by *Base Color*, *Transmission Weight* turns the rest into glass-like refraction and *Subsurface Weight* replaces the diffuse of what is left
by subsurface scattering. The coat sits on top of everything; *Emission Color* is added.

The Houdini node keeps the Cycles defaults, which are the core's and not Blender's interface defaults: *Specular IOR Level* is `0` (no dielectric
specular at all; Blender's interface sets `0.5`, the neutral value). Set it to `0.5` for the look the pictures on this page have.
""",
     params={
         "distribution": "Microfacet distribution of the specular and transmission lobes. `ggx` is single scattering GGX; `multi_ggx` adds the energy that single scattering loses between microfacets, so rough metals and glass stay brighter.",
         "subsurface_method": "How subsurface scattering is computed. `burley` is a fast diffusion approximation; `random_walk` follows light inside the object and respects thickness and the real shape; `random_walk_skin` is the random walk with a physically based skin model (it uses *Subsurface IOR* and *Subsurface Anisotropy*).",
         "base_color": "Color of the diffuse reflection, of the metal's reflectance when *Metallic* is 1, and of the subsurface and sheen tints.",
         "metallic": "Blends from a dielectric (0) to a metal (1). A metal has no diffuse, no transmission and reflects with *Base Color*.",
         "roughness": "Roughness of the specular, metal and transmission lobes. 0 is a mirror, 1 fully rough.",
         "ior": "Index of refraction of the dielectric: sets the strength of the specular reflection at grazing angles and the bending of transmitted light.",
         "alpha": "Opacity: 1 is opaque, 0 lets every ray through as if the surface was not there.",
         "diffuse_roughness": "Roughness of the diffuse lobe. 0 is Lambert; higher values flatten the shading like a rough powdery surface (Oren-Nayar).",
         "subsurface_weight": "Blends the diffuse base to subsurface scattering. 0 off, 1 fully subsurface.",
         "subsurface_scale": "Scale of the scattering distances, in scene units, multiplied with *Subsurface Radius*.",
         "subsurface_radius": "Mean free path of red, green and blue light: how far each color travels inside the object. Different values per channel tint the scattering (skin: red travels farthest).",
         "subsurface_ior": "Index of refraction of the subsurface medium. Used by the `random_walk_skin` method only.",
         "subsurface_anisotropy": "Direction light prefers to scatter in inside the medium: 0 uniform, towards 1 forwards. Random walk methods only.",
         "specular_ior_level": "Strength of the dielectric specular reflection. 0.5 is the neutral value (the reflection of *IOR*), 0 removes it, 1 doubles the reflectance at normal incidence. The core's default is 0.",
         "specular_tint": "Tints the dielectric specular reflection at normal incidence.",
         "anisotropic": "Stretches the specular and metal highlights along or across the tangent: 0 round, 1 a thin streak (brushed metal).",
         "anisotropic_rotation": "Rotates the direction of the anisotropy around the normal, in turns (1 is a full rotation).",
         "transmission_weight": "Blends the dielectric from opaque to transmission: 1 is glass-like refraction with *Base Color* as the tint.",
         "sheen_weight": "Strength of the sheen layer: the soft rim of light on fabrics and dust.",
         "sheen_roughness": "Roughness of the sheen: low values give a tight rim, high a broad one.",
         "sheen_tint": "Color of the sheen.",
         "coat_weight": "Strength of the clear coat layer on top of the surface (car paint, lacquer). 0 off.",
         "coat_roughness": "Roughness of the coat. 0 is a mirror coat.",
         "coat_ior": "Index of refraction of the coat.",
         "coat_tint": "Color the coat absorbs the light below it with: it tints what is under the coat.",
         "coat_normal": "Normal of the coat, independent of the base's. Not wired: the interpolated surface normal.",
         "emission_color": "Color of the light the surface emits.",
         "emission_strength": "Strength of the emission, multiplied with *Emission Color*.",
         "thin_film_thickness": "Thickness of a thin transparent layer on the surface, in nanometers. 0 is off; hundreds of nanometers give soap-bubble and oil-slick interference colors. Cycles 4.4.0 applies it to the dielectric and transmission lobes, not to the metal (Blender 5.2 does).",
         "thin_film_ior": "Index of refraction of the thin film layer.",
     },
     outputs={"BSDF": "The shader (a closure): wire it to the Surface output of the material."},
     karma="""
The nearest Karma node is [MtlX Standard Surface|Node:vop/mtlxstandard_surface]. The delegate renders Standard Surface and OpenPBR materials through this same closure
and measures them against Karma 22 within about 12 % on the test scenes (docs/karma_parity.md in the delegate's repository); metals, sheen and clear coat differ most, sheen by about 0.09
absolute. Karma and Storm ignore `outputs:cycles:surface`: they show the UsdPreviewSurface that the Material Library writes next to a Principled BSDF (base color,
metallic, roughness, IOR, opacity, coat and emission parameters carry over) and nothing else of this node.
""",
     tips=["Thin film has no Karma test and Cycles 4.4.0 leaves metals out of it.",
           "A Principled BSDF with *Transmission Weight* 1 wants closed geometry; the shaderball's shell is closed, a flat card is not."],
     images=["principled_plastic", "principled_metal", "principled_glass", "principled_subsurface", "principled_coat", "principled_sheen",
             "principled_anisotropic", "principled_emission", "principled_thinfilm"],
     related=["glossy_bsdf", "glass_bsdf", "subsurface_scattering", "principled_hair_bsdf", "principled_volume"])

node("diffuse_bsdf", "Matte reflection: light scattered equally in all directions (Lambert, or Oren-Nayar when rough).",
     "The simplest opaque surface. With *Roughness* 0 it is a Lambert diffuse; higher roughness flattens the shading like a rough, powdery surface.",
     params={"color": "Color of the reflection (its albedo).", "roughness": "Roughness of the diffuse lobe: 0 is Lambert, 1 the roughest Oren-Nayar."},
     outputs={"BSDF": "The shader (a closure)."},
     karma="Renders as a UsdPreviewSurface (color and roughness) in Karma and Storm, where the `cycles` terminal is ignored.",
     images=["diffuse_bsdf"], related=["translucent_bsdf", "principled_bsdf", "sheen_bsdf"])

node("glossy_bsdf", "Shiny, mirror-like reflection of a dielectric-free (metal-like) surface.",
     "A reflection with no diffuse under it and no Fresnel: it reflects *Color* at every angle, like polished metal. For a surface with a real Fresnel and a diffuse base use the Principled BSDF; for a conductor with a physical Fresnel use the [Metallic BSDF|Node:vop/cycles_metallic_bsdf].",
     params={"color": "Color of the reflection.", "distribution": "Microfacet distribution. `ggx` and `beckmann` are single scattering, `multi_ggx` adds the energy lost between microfacets, `ashikhmin_shirley` is the older Ashikhmin-Shirley model.",
             "roughness": "Roughness: 0 is a mirror.", "anisotropy": "Stretches the highlight along (positive) or across (negative) the tangent.",
             "rotation": "Rotates the anisotropy direction around the normal, in turns."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["glossy_bsdf", "glossy_bsdf_aniso"], related=["metallic_bsdf", "principled_bsdf", "glass_bsdf"])

node("metallic_bsdf", "Reflection of a conductor, with either a physical Fresnel (IOR and extinction) or the artist-friendly F82 tint.",
     "Reflection of a metal. `fresnel_type` picks how the color is produced: `f82` takes *Color* (the reflectance at normal incidence) and *Edge Tint* (the reflectance at about 82 degrees) and needs no refractive indices; `physical_conductor` takes the complex index of refraction (*IOR* and *Extinction*), which is what measured metal data gives.",
     params={"color": "Reflectance at normal incidence (`f82` type).", "distribution": "Microfacet distribution of the lobe.",
             "fresnel_type": "`physical_conductor`: *IOR* and *Extinction* define the Fresnel. `f82`: *Color* and *Edge Tint* define it.",
             "edge_tint": "Reflectance near grazing angles, at about 82 degrees (`f82` type).",
             "ior": "Real part of the index of refraction of the conductor, per color channel (`physical_conductor` type).",
             "k": "Extinction coefficient (imaginary part of the index of refraction), per color channel (`physical_conductor` type).",
             "roughness": "Roughness: 0 is a mirror.", "anisotropy": "Stretches the highlight along (positive) or across (negative) the tangent.",
             "rotation": "Rotates the anisotropy direction around the normal, in turns."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["metallic_bsdf"], related=["glossy_bsdf", "principled_bsdf"])

node("glass_bsdf", "Glass: reflection and refraction with a Fresnel mix, for closed solid geometry.",
     "Mixes a reflection and a refraction according to the Fresnel equations of *IOR*. A surface with this shader needs a closed shell: rays that enter are refracted and leave through the other side.",
     params={"color": "Tint of the transmitted light.", "distribution": "Microfacet distribution of the reflection and refraction.", "roughness": "Roughness: 0 is clear glass, higher values frost it.",
             "IOR": "Index of refraction: 1 is no bending, 1.45 glass, 1.33 water."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["glass_bsdf"], related=["refraction_bsdf", "principled_bsdf", "transparent_bsdf"])

node("refraction_bsdf", "Refraction only, without the reflection that glass has.",
     "Bends the light that passes through, with no reflection. Combine it with a [Glossy BSDF|Node:vop/cycles_glossy_bsdf] weighted by a [Fresnel|Node:vop/cycles_fresnel] to build glass by hand; the [Glass BSDF|Node:vop/cycles_glass_bsdf] does that in one node.",
     params={"color": "Tint of the transmitted light.", "distribution": "Microfacet distribution.", "roughness": "Roughness: 0 is clear.", "IOR": "Index of refraction."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["refraction_bsdf"], related=["glass_bsdf", "translucent_bsdf"])

node("translucent_bsdf", "Light that passes diffusely through a thin surface, like a leaf or a lampshade.",
     "Scatters the light that arrives from the back to the front diffusely. Unlike a refraction it does not bend the view of what is behind.",
     params={"color": "Color of the light passing through."}, outputs={"BSDF": "The shader (a closure)."},
     images=["translucent_bsdf"], related=["diffuse_bsdf", "transparent_bsdf"])

node("transparent_bsdf", "A surface that is not there: rays pass straight through, tinted by *Color*.",
     "Lets rays continue in a straight line, multiplied by *Color*. Use it in a [Mix Shader|Node:vop/cycles_mix_closure] to cut holes, or alone for a see-through tinted film. It does not bend the view as glass does.",
     params={"color": "Color the transmitted light is multiplied by."}, outputs={"BSDF": "The shader (a closure)."},
     images=["transparent_bsdf"], related=["holdout", "glass_bsdf", "mix_closure"])

node("sheen_bsdf", "The soft rim of light of cloth and dust.",
     "A grazing-angle layer of light that fabrics show where fibres stick out. Add it over a diffuse with an [Add Shader|Node:vop/cycles_add_closure], or use the Principled BSDF's sheen.",
     params={"color": "Color of the sheen.", "roughness": "Roughness of the sheen: low is a tight rim, high a broad one.",
             "distribution": "`microfiber` is the newer model (soft, cloth-like), `ashikhmin` the older Ashikhmin velvet."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["sheen_bsdf"], related=["principled_bsdf", "diffuse_bsdf"])

node("toon_bsdf", "Cartoon shading: the lobe is a flat disc with a soft edge instead of a gradient.",
     "A non-photorealistic diffuse or glossy lobe whose brightness is constant inside *Size* and falls off linearly over *Smooth*. Karma has no toon shader (docs/karma_parity.md lists it as not done) and the delegate has no test scene for it.",
     params={"color": "Color of the lobe.", "component": "`diffuse` for flat cartoon shading, `glossy` for a hard highlight.",
             "size": "Angle of the lit area as a fraction of 90 degrees (1 is the whole hemisphere).", "smooth": "Width of the soft edge, as a fraction of 90 degrees. 0 is a hard edge."},
     outputs={"BSDF": "The shader (a closure)."},
     images=["toon_bsdf", "toon_bsdf_glossy"], related=["diffuse_bsdf", "glossy_bsdf"])

node("subsurface_scattering", "Light that enters the surface, scatters inside and leaves elsewhere: skin, wax, marble, milk.",
     "Scatters light below the surface. *Radius* is the mean free path per color channel, multiplied by *Scale*; it controls how far each color travels: for skin red travels farthest, which gives the warm bleeding into shadows.",
     params={"color": "Color the light has after the scattering (the albedo).", "method": "`burley` (a diffusion approximation, fast), `random_walk` (follows the light inside the real shape) or `random_walk_skin` (random walk with a skin model that uses *IOR* and *Anisotropy*).",
             "scale": "Scale of the scattering distances, in scene units.", "radius": "Mean free path of red, green and blue.",
             "subsurface_ior": "Index of refraction of the medium (used by the random walk methods).", "subsurface_roughness": "Roughness of the surface the light enters through (used by `random_walk_skin`).",
             "subsurface_anisotropy": "Direction light prefers to scatter in: 0 uniform, towards 1 forwards (random walk methods)."},
     outputs={"BSSRDF": "The shader (a closure). Wire it to the Surface output, or add a reflection with an [Add Shader|Node:vop/cycles_add_closure]."},
     karma="Karma's Standard Surface subsurface is also a random walk; on a sphere Karma 22 shows the same bleeding into the shadow side and a different lit-side level (lit side noisier and darker, within 35 %). Random walk SSS alone has no scene of its own in the tests.",
     images=["subsurface_scattering"], related=["principled_bsdf", "translucent_bsdf"])

node("hair_bsdf", "Simple hair shading: a reflection or a transmission lobe along the strand.",
     "The older hair model: one lobe per node. For hair that behaves like real fibres use the [Principled Hair BSDF|Node:vop/cycles_principled_hair_bsdf]. The strand direction is the tangent; on a surface mesh that is the surface tangent.",
     params={"color": "Color of the lobe.", "component": "`reflection` (the glint off the outside) or `transmission` (the light passing through the strand).",
             "offset": "Tilts the highlight along the strand, in radians (the tilt of the cuticle scales).", "roughness_u": "Roughness of the lobe in the U direction; different U and V stretch the highlight.", "roughness_v": "Roughness of the lobe in the V direction.",
             "tangent": "Strand direction. Not wired: the surface tangent."},
     outputs={"BSDF": "The shader (a closure)."},
     karma="Karma's hair nodes (`kma_hair`, `kma_fur`) are translated to the Principled Hair BSDF, not to this one.",
     images=["hair_bsdf"], related=["principled_hair_bsdf", "hair_info"])

node("principled_hair_bsdf", "Physically based hair and fur: reflection, transmission and secondary reflection lobes, with melanin or direct coloring.",
     """
Models light in a hair fibre as three lobes: *R* (the reflection off the cuticle), *TT* (transmission through the fibre) and *TRT* (a secondary reflection). Two models exist: `Chiang` (the
production model of Disney's Chiang, *Roughness* and *Radial Roughness* are its longitudinal and azimuthal controls) and `Huang` (Huang's microfacet fibre model, it uses *Aspect Ratio* and per-lobe controls *R*, *TT* and *TRT*).
*Parametrization* chooses how the color is given: direct coloring, melanin concentration (hair pigments) or an absorption coefficient.
""",
     params={"model": "`Chiang` or `Huang`.", "parametrization": "`Direct coloring` (*Color*), `Melanin concentration` (*Melanin*, *Melanin Redness*, *Tint*) or `Absorption coefficient` (*Absorption Coefficient*).",
             "color": "Color of the hair (direct coloring).", "melanin": "Amount of the pigment: 0 white, 1 black.", "melanin_redness": "Ratio of the red-brown pheomelanin to the dark eumelanin.",
             "tint": "Tints the hair (melanin concentration).", "absorption_coefficient": "Absorption per color channel (absorption coefficient parametrization).",
             "aspect_ratio": "Elliptic cross section of the fibre (`Huang` only): 1 is round.", "offset": "Tilt of the cuticle scales, in radians: shifts the lobes along the strand.",
             "roughness": "Longitudinal roughness of the lobes.", "radial_roughness": "Azimuthal roughness (`Chiang` only).", "coat": "Makes the fibre shinier, like a coat of oil or conditioner (`Chiang`). 0 is off.",
             "ior": "Index of refraction of the fibre.", "random_roughness": "How much the roughness varies with *Random*.", "random_color": "How much the color varies with *Random*.",
             "random": "A random value between 0 and 1 per strand, which *Random Roughness* and *Random Color* use. Wire a hash of the strand, for example a [White Noise Texture|Node:vop/cycles_white_noise_texture] of the [Curves Info|Node:vop/cycles_hair_info] `index`.",
             "R": "Strength of the reflection lobe (`Huang` only).", "TT": "Strength of the transmission lobe (`Huang` only).", "TRT": "Strength of the secondary reflection lobe (`Huang` only)."},
     outputs={"BSDF": "The shader (a closure)."},
     karma="The delegate translates `kma_hair`, `kma_fur`, `kma_melanin` and `ND_chiang_hair_*` to this node: within 10 % of the mean strand color of Karma 22. Medulla and wetness of `kma_fur` have no counterpart.",
     images=["principled_hair_bsdf"], related=["hair_bsdf", "hair_info", "principled_bsdf"])

node("ray_portal_bsdf", "The end of a light portal: sends the ray on to a given position and direction.",
     "Teleports the ray to *Position* and continues it along *Direction*, as the exit of a portal. The delegate loads the node; it sets up no portal geometry, so it has no scene in the tests.",
     params={"color": "Color the continuing ray is multiplied by.", "position": "Where the ray continues from.", "direction": "Direction the ray continues in."},
     outputs={"BSDF": "The shader (a closure)."}, related=["transparent_bsdf"])

node("emission", "Light emitted by the surface (or, with the Volume signature, by a volume).",
     "Makes the surface emit light of *Color* x *Strength*. With the *Volume* signature (a menu on the node) it is a volume closure and goes to the Volume output. A mesh with an emission shader lights the rest of the scene through global illumination.",
     params={"color": "Color of the light.", "strength": "Strength (radiance) of the emission."},
     outputs={"emission": "The shader (a closure)."},
     karma="Karma renders the UsdPreviewSurface written next to it (emissive color); `ND_uniform_edf` of MaterialX is translated to this node.",
     tips=["Volumes: switch the *Signature* to *Volume*, wire to the Volume output of the builder."],
     images=["emission", "emission_volume"], related=["principled_bsdf", "holdout", "add_closure"])

node("holdout", "Cuts a hole in the render: the surface renders as alpha 0 and black.",
     "The matte of a compositing set-up: where the camera sees the surface the render has alpha 0 and no color. Karma's counterpart is the object's Holdout Mode.",
     outputs={"holdout": "The shader (a closure)."}, related=["transparent_bsdf"])

node("mix_closure", "Blends two shaders.",
     "Mixes *Closure1* and *Closure2* by *Fac*: 0 is all the first, 1 all the second. Both can be surface or both volume closures; the *Signature* menu picks which. Wire a texture or a [Fresnel|Node:vop/cycles_fresnel] to *Fac* for masks and layers.",
     params={"fac": "Mix factor: 0 gives *Closure1*, 1 gives *Closure2*.", "closure1": "First shader.", "closure2": "Second shader."},
     outputs={"closure": "The mixed shader."}, images=["mix_closure"], related=["add_closure", "fresnel", "layer_weight"])

node("add_closure", "Adds two shaders: the light of both.",
     "Adds the result of the two shaders. Unlike the Mix Shader there is no weight, so the energy adds up: take care with two reflective shaders. Surface or volume, by the *Signature* menu.",
     params={"closure1": "First shader.", "closure2": "Second shader."}, outputs={"closure": "The summed shader."},
     images=["add_closure"], related=["mix_closure"])

# ===================================================================================================== volumes
node("absorption_volume", "A medium that only absorbs light: colored, clear fog or dye.",
     "Light passing through is multiplied by `exp(-density x distance x (1 - color))` per channel. The volume is dark where it is thick, tinted by what it lets through. It does not scatter, so it never looks lit from the side.",
     params={"color": "Color of the light that passes through (the transmittance per unit of density).", "density": "How strongly the medium absorbs: higher is denser."},
     outputs={"volume": "The shader (a closure): wire it to the Volume output of the material."},
     karma="`kma_volume` and the MaterialX absorption volume are translated to the Cycles absorption, scatter and emission closures (docs/features.md of the delegate's repository).",
     tips=["A volume material is applied to a closed mesh (or a VDB volume primitive): the volume fills the inside of the mesh. The images on this page put the volume inside the shaderball."],
     images=["absorption_volume"], related=["scatter_volume", "principled_volume"])

node("scatter_volume", "A medium that scatters light: milk, clouds, smoke without absorption.",
     "Light that enters is scattered in new directions. *Anisotropy* decides whether it prefers to go on (forward, positive) or return (backward, negative), as small particles do. The *Phase* menu chooses the model of the scattering; `Henyey-Greenstein` is the default one-parameter model.",
     params={"color": "Color of the scattered light (the albedo).", "density": "How strongly the medium scatters: higher is denser.", "anisotropy": "Preferred direction of the scattering, from -1 (back) through 0 (uniform) to 1 (forward). Henyey-Greenstein phase.",
             "IOR": "Index of refraction of the particles (Fournier-Forand phase).", "backscatter": "Fraction of light scattered backwards (Fournier-Forand phase).",
             "alpha": "Shape of the phase function (Draine phase).", "diameter": "Diameter of the particles in micrometers (Mie and Draine phases).",
             "phase": "Phase function: `Henyey-Greenstein`, `Mie`, `Fournier-Forand`, `Rayleigh` or `Draine`."},
     outputs={"volume": "The shader (a closure): wire it to the Volume output."},
     images=["scatter_volume", "scatter_volume_aniso"], related=["absorption_volume", "principled_volume"])

node("principled_volume", "All-round volume: scattering, absorption, emission and blackbody fire in one node, driven by density and temperature.",
     "The Principled Volume combines a scattering medium (*Color*, *Density*, *Anisotropy*), extra absorption (*Absorption Color*), emission and blackbody radiation from a *Temperature*. On a mesh the constants apply everywhere; on a VDB volume primitive the *attribute* fields name the grids (`density`, `color`, `temperature`) that multiply them.",
     params={"density_attribute": "Name of the attribute or grid that multiplies *Density*. Not found: 1.", "color_attribute": "Name of the attribute or grid that multiplies *Color*.",
             "temperature_attribute": "Name of the attribute or grid that gives the temperature for the blackbody.", "color": "Color of the scattering medium.",
             "density": "Density of the medium.", "anisotropy": "Preferred scattering direction, from -1 (back) to 1 (forward).",
             "absorption_color": "Color of the extra absorption.", "emission_strength": "Strength of the emission.", "emission_color": "Color of the emission.",
             "blackbody_intensity": "Strength of the light emitted by the heat of *Temperature*.", "blackbody_tint": "Tints the blackbody light.",
             "temperature": "Temperature in Kelvin. Constant here, or the `temperature_attribute` grid multiplies it."},
     outputs={"volume": "The shader (a closure): wire it to the Volume output."},
     karma="Karma's pyro shader (`kma_pyroshader`) maps onto the same closures; Karma's default smoke without a material is much more opaque and brighter than Cycles' grey default (docs/karma_parity.md of the delegate's repository).",
     images=["principled_volume", "principled_volume_fire"], related=["absorption_volume", "scatter_volume", "volume_info"])

# ===================================================================================================== textures
_TEX_NOTE = "Not wired, the *Vector* input is the mesh's *Generated* coordinate (0 to 1 across the bounding box, plain and subdivided meshes)."
node("checker_texture", "A checkerboard of two colors.", "Alternates *Color 1* and *Color 2* in a 3D checker pattern. *Scale* is the number of squares per unit of the coordinate. " + _TEX_NOTE,
     params={"color1": "First color.", "color2": "Second color.", "scale": "Squares per unit of the coordinate."},
     outputs={"color": "The color of the square.", "fac": "1 on the squares of *Color 1*, 0 on the others."},
     images=["checker_texture"], related=["brick_texture", "mapping"])
node("brick_texture", "A brick wall pattern with mortar.",
     "Bricks in rows, each tinted between *Color 1* and *Color 2* by a random value per brick, with mortar between. Every *Offset Frequency*-th row is shifted by *Offset* x the brick width, and the bricks of every *Squash Frequency*-th row are *Squash* times as wide. " + _TEX_NOTE,
     params={"offset": "How far the shifted rows move, as a fraction of the brick width.", "offset_frequency": "Every how many rows the shift is applied.",
             "squash": "Factor the brick width of the squashed rows is multiplied by.", "squash_frequency": "Every how many rows the squash is applied.",
             "color1": "First brick color.", "color2": "Second brick color.", "mortar": "Color of the mortar.", "scale": "Size of the pattern.",
             "mortar_size": "Thickness of the mortar.", "mortar_smooth": "Softens the edge between mortar and brick.", "bias": "Shifts the random tint of the bricks: positive values favour *Color 2*, negative *Color 1*.",
             "brick_width": "Width of a brick.", "row_height": "Height of a row."},
     outputs={"color": "The color of the brick or the mortar.", "fac": "The mortar mask: 1 in the mortar, 0 on the bricks."},
     images=["brick_texture"], related=["checker_texture"])
node("noise_texture", "Smooth fractal noise: clouds, marble, rock.",
     "Fractal Perlin noise in 1D to 4D. *Detail* adds octaves, *Roughness* sets how much each octave contributes, *Distortion* warps the coordinate by noise. " + _TEX_NOTE,
     params={"dimensions": "Dimension of the noise: `1D` to `4D`. 4D uses *W*.", "type": "Fractal type: `multifractal`, `fBM`, `hybrid_multifractal`, `ridged_multifractal`, `hetero_terrain`.",
             "use_normalize": "Maps the result to the range 0 to 1.", "w": "4th coordinate (`4D`), or the position in 1D.", "scale": "Scale of the noise: higher gives smaller features.",
             "detail": "Number of octaves added on top of the base noise.", "roughness": "How much each higher octave adds, 0 to 1.", "lacunarity": "Frequency factor between octaves.",
             "offset": "Offset of the noise for the `hybrid_multifractal`, `ridged_multifractal` and `hetero_terrain` types.", "gain": "Gain for the `hybrid_multifractal` and `ridged_multifractal` types.",
             "distortion": "Warps the coordinate by a noise before evaluating."},
     outputs={"fac": "The noise as a float.", "color": "The noise as a color (three decorrelated noises)."},
     images=["noise_texture"], related=["voronoi_texture", "white_noise_texture", "gabor_texture", "rgb_ramp", "map_range", "bump"])
node("voronoi_texture", "Cellular noise: distance to random points, cell colors and positions.",
     "Scatters a random point in each cell of a grid and measures distances to them. *Feature* chooses what is measured; the outputs give distance, cell color, point position and radius. " + _TEX_NOTE,
     params={"dimensions": "`1D` to `4D`.", "metric": "Distance function: `euclidean`, `manhattan`, `chebychev`, `minkowski`.",
             "feature": "What to measure: `f1` (nearest point), `f2` (second nearest), `smooth_f1`, `distance_to_edge`, `n_sphere_radius`.", "use_normalize": "Normalizes the distance to 0..1 for `f1`, `f2`, `smooth_f1`.",
             "w": "4th coordinate (`4D`).", "scale": "Cells per unit.", "detail": "Octaves of the fractal (needs *Roughness*).", "roughness": "Contribution of higher octaves.",
             "lacunarity": "Frequency factor between octaves.", "smoothness": "Smoothing of `smooth_f1` cells.", "exponent": "Exponent of the `minkowski` metric.",
             "randomness": "How much the points move inside their cells: 0 is a regular grid, 1 random."},
     outputs={"distance": "The distance to the feature.", "color": "A random color per cell.", "position": "The position of the nearest point.", "w": "The `w` of the nearest point (`4D`).",
              "radius": "The radius of the `n_sphere_radius` feature."},
     images=["voronoi_texture", "voronoi_edge"], related=["noise_texture", "checker_texture"])
node("wave_texture", "Bands or rings, with noise distortion: wood grain, marble veins.",
     "Repeating bands (along a direction) or rings (around an axis) of a profile, distorted by noise. " + _TEX_NOTE,
     params={"wave_type": "`bands` or `rings`.", "bands_direction": "Axis of the bands: `x`, `y`, `z` or `diagonal`.", "rings_direction": "Axis of the rings: `x`, `y`, `z` or `spherical`.",
             "profile": "Wave profile: `sine`, `saw` or `tri`.", "scale": "Waves per unit.", "distortion": "How strongly noise bends the waves.", "detail": "Octaves of the distorting noise.",
             "detail_scale": "Scale of the detail.", "detail_roughness": "Contribution of higher octaves of the distortion.", "phase": "Shifts the waves."},
     outputs={"color": "The wave as a color (gray).", "fac": "The wave as a float."},
     images=["wave_texture"], related=["noise_texture", "gradient_texture"])
node("magic_texture", "A psychedelic pattern of sine waves.", "Colorful interference pattern of sines, *Depth* iterations deep. " + _TEX_NOTE,
     params={"depth": "Number of iterations of the pattern.", "scale": "Size of the pattern.", "distortion": "Distorts the pattern."},
     outputs={"color": "The pattern as a color.", "fac": "The average of the three channels."},
     images=["magic_texture"], related=["noise_texture"])
node("gradient_texture", "Gradients: linear, radial, spherical and more.",
     "Turns the coordinate into a ramp, `linear` in X, `radial` around Z, `spherical` from the centre... Feed it to a [Color Ramp|Node:vop/cycles_rgb_ramp] to color it. " + _TEX_NOTE,
     params={"gradient_type": "`linear`, `quadratic`, `easing`, `diagonal`, `radial`, `quadratic_sphere` or `spherical`."},
     outputs={"color": "The gradient as a color (gray).", "fac": "The gradient as a float."},
     images=["gradient_texture"], related=["rgb_ramp"])
node("gabor_texture", "Gabor noise: stripes with a direction, like brushed or wood-grain structure.",
     "Sparse convolution noise of oriented waves, new in Cycles 4.4. In `2D` the direction follows *Orientation* (angle), in `3D` *Orientation* is a vector. *Anisotropy* controls how much the pattern follows the direction. " + _TEX_NOTE,
     params={"type": "`2D` or `3D`.", "scale": "Size of the pattern.", "frequency": "Frequency of the waves.", "anisotropy": "0 isotropic, 1 all waves along the orientation.",
             "orientation_2d": "Angle of the waves in radians (`2D`).", "orientation_3d": "Direction of the waves (`3D`)."},
     outputs={"value": "The noise value.", "phase": "The phase of the waves.", "intensity": "The intensity of the waves."},
     images=["gabor_texture"], related=["noise_texture"])
node("white_noise_texture", "A random value per point: no coherence, no scale.", "Hashes the coordinate to a random value: every point is unrelated to its neighbours. Used to randomize things per object, per point or per face.",
     params={"dimensions": "`1D` to `4D`: the number of coordinates that go into the hash.", "w": "4th coordinate (`4D`)."},
     outputs={"value": "A random float.", "color": "A random color."},
     images=["white_noise_texture"], related=["noise_texture"])
node("image_texture", "Reads an image file.",
     "Looks up a file at a coordinate. UDIM tile patterns are found next to the file, like `UsdUVTexture` does. Not wired, the *Vector* is the Generated coordinate: for a UV mapping wire a [UV Map|Node:vop/cycles_uvmap] node (`attribute` `st`) to *Vector*, as the picture does.",
     params={"filename": COMMON["filename"], "colorspace": COMMON["colorspace"], "alpha_type": "How the alpha of the file is interpreted: `unassociated` (straight), `associated` (premultiplied), `channel_packed`, `ignore`, `auto`.",
             "interpolation": "`linear`, `closest`, `cubic` or `smart`.", "extension": "What is outside 0..1: `periodic` repeats, `clamp` extends the edge, `black` is empty, `mirror` mirrors.",
             "projection": "`flat` (use the coordinate as is), `box`, `sphere` or `tube` projections.", "projection_blend": "Blend between the sides of the `box` projection.",
             "tiles": "UDIM tile numbers found."},
     outputs={"color": "The color of the image.", "alpha": "The alpha of the image."},
     karma="Same file as `UsdUVTexture` / MaterialX `image`: UDIM through `<UDIM>`, `<UVTILE>` and `%(UDIM)d` patterns gives the same image in Karma; per-input OCIO color spaces other than auto, raw and sRGB are not passed.",
     images=["image_texture"], related=["uvmap", "environment_texture", "hsv"])
node("environment_texture", "Reads an image as a spherical environment (HDRI), looked up by direction.",
     "Maps a lat-long (`equirectangular`) or mirror ball image onto directions. Not wired, *Vector* is the Generated coordinate: wire a direction (for example the [Geometry|Node:vop/cycles_geometry] `normal` or `incoming`) to it.",
     params={"filename": COMMON["filename"], "colorspace": COMMON["colorspace"], "alpha_type": COMMON["alpha_type"], "interpolation": COMMON["interpolation"],
             "projection": "`equirectangular` (lat-long) or `mirror_ball`."},
     outputs={"color": "The color of the image.", "alpha": "The alpha of the image."}, related=["image_texture", "sky_texture"])
node("sky_texture", "Procedural sky: Preetham, Hosek-Wilkie or the Nishita atmosphere with a sun.",
     "Generates the color of a sky for a direction. Not wired, *Vector* is the Generated coordinate: wire a direction to it. The delegate's own sky for dome lights is the *Sky Atmosphere* of Karma; this node has only smoke bounds in the tests and no Blender comparison.",
     params={"sky_type": "`preetham`, `hosek_wilkie` or `nishita_improved` (physical atmosphere).", "sun_direction": "Direction of the sun (`preetham` and `hosek_wilkie`).", "turbidity": "Haziness of the atmosphere (`preetham` and `hosek_wilkie`).",
             "ground_albedo": "Reflectivity of the ground (`hosek_wilkie`).", "sun_disc": "Draws the sun disc (`nishita_improved`).", "sun_size": "Angular size of the sun in radians (`nishita_improved`).",
             "sun_intensity": "Strength of the sun (`nishita_improved`).", "sun_elevation": "Elevation of the sun in radians (`nishita_improved`).", "sun_rotation": "Rotation of the sun in radians (`nishita_improved`).",
             "altitude": "Height of the viewer above sea level, in meters (`nishita_improved`).", "air_density": "Density of air molecules (`nishita_improved`).", "dust_density": "Density of dust particles (`nishita_improved`).",
             "ozone_density": "Density of ozone (`nishita_improved`)."},
     outputs={"color": "The color of the sky."}, related=["environment_texture"])
node("ies_light", "Looks up the intensity of an IES light profile by direction.", "Reads the photometric data of an `.ies` file and gives the relative intensity for a direction, to shape a light's emission.",
     params={"filename": "IES profile file.", "strength": "Multiplier on the result."}, outputs={"fac": "The intensity for the direction."}, related=["light_falloff"])
node("point_density_texture", "Density of a point cloud or voxel file at a position.", "Reads a point cloud or volume file and gives its density and color at a position. The delegate loads the node; its object transform is not read and there is no scene of it in the tests.",
     params={"filename": "File with the points or voxels.", "space": "Coordinates in `object` or `world` space.", "interpolation": "`linear`, `closest`, `cubic` or `smart`."},
     outputs={"density": "Density at the position.", "color": "Color at the position."}, related=["volume_info"])

# ===================================================================================================== color
node("mix_color", "Blends two colors with a blend mode.", "The compositing blend modes (`mix`, `add`, `multiply`, `screen`, `overlay`...) on two colors, weighted by *Fac*.",
     params={"blend_type": "How *A* and *B* are combined: the usual compositing blend modes.",
             "fac": "Weight of *B*.", "a": "First color.", "b": "Second color.", "use_clamp_result": "Clamps the result to 0..1.", "use_clamp": "Clamps *Fac* to 0..1."},
     outputs={"result": "The blended color."}, images=["mix_color"], related=["mix_float", "mix_vector"])
node("invert", "Inverts a color: 1 minus the color.", "Blends between the color and its inverse by *Fac*.", params={"fac": "Amount of the inversion.", "color": "Color to invert."}, outputs={"color": "The inverted color."})
node("hsv", "Shifts hue, saturation and value of a color.", "Converts to HSV, changes the three, converts back. *Hue* 0.5 is no change.",
     params={"hue": "Shift of the hue, 0.5 is neutral.", "saturation": "Saturation multiplier, 1 is neutral.", "value": "Value multiplier, 1 is neutral.", "fac": "Blend between the input and the result.", "color": "Color to adjust."},
     outputs={"color": "The adjusted color."}, images=["hsv"], related=["gamma", "brightness_contrast"])
node("gamma", "Applies a gamma power to a color.", "Raises each channel to the power *Gamma*.", params={"color": "Input color.", "gamma": "Exponent."}, outputs={"color": "The result."})
node("brightness_contrast", "Brightness and contrast of a color.", "Adds *Bright* and scales around the mid-gray by *Contrast*.",
     params={"color": "Input color.", "bright": "Added to the color.", "contrast": "Contrast: positive increases."}, outputs={"color": "The result."})
node("rgb_curves", "Remaps a color through curves.", "A combined curve and one per channel, as Houdini ramp parameters over `min_x` to `max_x`. The result is blended with the input by *Fac*.",
     params={"min_x": "Input value of the left end of the curves.", "max_x": "Input value of the right end of the curves.", "extrapolate": "Continues the curves beyond the ends.", "fac": "Blend between the input and the result.", "value": "Color to remap.",
             "curve_c": "Combined curve (all channels).", "curve_r": "Red curve.", "curve_g": "Green curve.", "curve_b": "Blue curve."}, outputs={"value": "The remapped color."})
node("light_falloff", "Changes how the light of a light shader falls off with distance.", "Gives the quadratic, linear and constant falloff of a light's intensity, to rework it with *Smooth*.",
     params={"strength": "Light strength in.", "smooth": "Smooths the falloff close to the light."}, outputs={"quadratic": "Inverse-square falloff (physical).", "linear": "Linear falloff.", "constant": "No falloff."})

# ===================================================================================================== vector
node("mapping", "Moves, rotates and scales coordinates.", "Applies a transform to a vector: as a `point`, `texture`, `vector` or `normal`. Feed a coordinate through it before a texture to place the pattern. The delegate has no `tex_mapping` on texture nodes: this node replaces it.",
     params={"mapping_type": "`point` (location, rotation and scale apply), `texture` (the inverse transform, as a texture is placed), `vector` (no location) or `normal`.", "vector": "Vector to transform.",
             "location": "Translation.", "rotation": "Euler rotation in radians.", "scale": "Scale."}, outputs={"vector": "The transformed vector."}, images=["mapping"], related=["texture_coordinate", "vector_rotate"])
node("normal", "A fixed direction and the dot product with a normal.", "Outputs the unit vector of *Direction* and its dot product with the input *Normal*.",
     params={"direction": "The fixed direction."}, outputs={"normal": "The normalized direction.", "dot": "Dot product of the normal and the direction."})
node("normal_map", "Turns a normal map color into a shading normal.", "Reads a color from a normal map and gives the perturbed normal, in `tangent`, `object` or `world` space (`blender_object` and `blender_world` are the Blender conventions). Tangent space needs a tangent: mikktspace tangents from the UV map named by *Attribute*.",
     params={"space": "Space of the map: `tangent`, `object`, `world`, `blender_object`, `blender_world`.", "attribute": "UV map for the tangent space (a primvar name, for example `st`).", "strength": "Strength: 0 is the geometric normal.", "color": "Normal map color, as read from the file (wire an [Image Texture|Node:vop/cycles_image_texture] with `raw` color space)."},
     outputs={"normal": "The perturbed normal."}, related=["bump", "image_texture"])
node("bump", "Bump mapping: perturbs the normal from a height.", "Evaluates a height at the point and its neighbours to tilt the normal, without moving the surface. Wire a texture to *Height* and the output to the *Normal* of a shader.",
     params={"invert": "Inverts the bump: low becomes high.", "use_object_space": "Computes the bump in object space.", "height": "Height at the point.", "sample_center": "Internal: Cycles fills it in when it compiles the Bump. Leave unwired.",
             "sample_x": "Internal, as *Sample Center*.", "sample_y": "Internal, as *Sample Center*.", "normal": "Normal to perturb. Not wired: the surface normal.",
             "strength": "How strongly the bump perturbs the normal: 0 none, 1 full.", "distance": "Distance the height maps to: the surface appears displaced by *Height* x *Distance* (scene units)."},
     outputs={"normal": "The perturbed normal."}, images=["bump"], related=["normal_map", "displacement"])
node("displacement", "Moves the surface along the normal.", "A height becomes a displacement. The terminal is `displacement` of the material: true displacement needs a displacement method on the object (`primvars:cycles:object:displacement_method`, Karma's `truedisplace`) and the dicing of flat meshes. No render scene of the node exists in the tests.",
     params={"space": "`object` or `world`.", "height": "Height at the point.", "midlevel": "Height that does not move the surface.", "scale": "Scale of the displacement.", "normal": "Normal to displace along."},
     outputs={"displacement": "The displacement (wire it to the Displacement output)."}, related=["bump", "vector_displacement"])
node("vector_displacement", "Moves the surface by a vector, e.g. from a displacement map.", "A vector (from a displacement map) becomes a displacement. No render scene of it in the tests.",
     params={"space": "`tangent`, `object` or `world`.", "attribute": "UV map for the tangent space.", "vector": "The displacement vector.", "midlevel": "Value that does not move the surface.", "scale": "Scale."}, outputs={"displacement": "The displacement."}, related=["displacement"])
node("vector_curves", "Remaps a vector through curves.", "One curve per axis, as Houdini ramps over `min_x` to `max_x`.",
     params={"min_x": "Input value of the left end.", "max_x": "Input value of the right end.", "extrapolate": "Continues the curves beyond the ends.", "fac": "Blend with the input.", "value": "Vector to remap.",
             "curve_x": "X curve.", "curve_y": "Y curve.", "curve_z": "Z curve."}, outputs={"value": "The remapped vector."})
node("vector_rotate", "Rotates a vector.", "Rotates around an axis, an axis of the coordinate system, or by Euler angles, about *Center*.",
     params={"rotate_type": "`axis` (angle around *Axis*), `x_axis`, `y_axis`, `z_axis` or `euler_xyz`.", "invert": "Rotates the opposite way.", "vector": "Vector to rotate.", "rotation": "Euler angles in radians (`euler_xyz`).",
             "center": "Point to rotate about.", "axis": "Rotation axis (`axis`).", "angle": "Angle in radians."}, outputs={"vector": "The rotated vector."}, related=["mapping"])
node("vector_transform", "Converts a vector between world, object and camera space.", "As a `vector` (direction), `point` (position) or `normal`.",
     params={"transform_type": "`vector`, `point` or `normal`.", "convert_from": "`world`, `object` or `camera`.", "convert_to": "`world`, `object` or `camera`.", "vector": "Vector to convert."}, outputs={"vector": "The converted vector."})
node("set_normal", "Replaces the shading normal by a vector.", "Outputs a normal made from *Direction*, to override the normal of the shaders it is wired to.", params={"direction": "The new normal."}, outputs={"normal": "The normal."})

# ===================================================================================================== converters
node("math", "Math on floats: arithmetic, trigonometry, rounding, comparisons.", "One operation on up to three floats. *Math Type* chooses it.",
     params={"math_type": "The operation. Most use *Value1* and *Value2* (the one-value functions only *Value1*); `multiply_add`, `compare`, `smoothmin`, `smoothmax` and `wrap` also use *Value3*.",
             "use_clamp": "Clamps the result to 0..1.", "value1": "First operand.", "value2": "Second operand.", "value3": "Third operand (`multiply_add`, `compare`, `smoothmin`, `smoothmax`, `wrap`)."}, outputs={"value": "The result."}, related=["vector_math", "map_range", "clamp"])
node("vector_math", "Math on vectors: dot, cross, normalize, reflect...", "One operation on up to three vectors. *Math Type* chooses it; the `value` output is for the operations that give a float (`dot_product`, `distance`, `length`).",
     params={"math_type": "The operation. `dot_product`, `distance` and `length` give their result in the `value` output, the others in `vector`.",
             "vector1": "First operand.", "vector2": "Second operand.", "vector3": "Third operand.", "scale": "Float operand (`scale`, `refract`)."}, outputs={"value": "The float result.", "vector": "The vector result."}, related=["math"])
node("clamp", "Limits a value.", "`minmax` clamps to between *Min* and *Max* (swapped if reversed); `range` clamps into the range whichever way round it is.",
     params={"clamp_type": "`minmax` or `range`.", "value": "Value to clamp.", "min": "Lower limit.", "max": "Upper limit."}, outputs={"result": "The clamped value."}, related=["map_range"])
node("map_range", "Remaps a float from one range to another.", "Maps *From Min..From Max* to *To Min..To Max*, linear, stepped or smooth. With `smoothstep` it turns a noise into a soft mask (the picture).",
     params={"range_type": "`linear`, `stepped`, `smoothstep` or `smootherstep`.", "value": "Value to remap.", "from_min": "Lower end of the input range.", "from_max": "Upper end of the input range.",
             "to_min": "Lower end of the output range.", "to_max": "Upper end of the output range.", "steps": "Number of steps (`stepped`).", "clamp": "Clamps the result to the output range."},
     outputs={"result": "The remapped value."}, images=["map_range"], related=["clamp", "vector_map_range"])
node("vector_map_range", "Remaps a vector from one range to another.", "As the Map Range, per component.",
     params={"range_type": "`linear`, `stepped`, `smoothstep` or `smootherstep`.", "vector": "Vector to remap.", "from_min": "Lower end of the input range.", "from_max": "Upper end of the input range.",
             "to_min": "Lower end of the output range.", "to_max": "Upper end of the output range.", "steps": "Number of steps (`stepped`).", "use_clamp": "Clamps the result."}, outputs={"vector": "The remapped vector."}, related=["map_range"])
node("mix_float", "Blends two floats.", "*A* and *B* weighted by *Fac*.", params={"fac": "Weight of *B*.", "a": "First value.", "b": "Second value.", "use_clamp": "Clamps *Fac* to 0..1."}, outputs={"result": "The blended value."}, related=["mix_color", "mix_vector"])
node("mix_vector", "Blends two vectors.", "*A* and *B* weighted by *Fac*.", params={"fac": "Weight of *B*.", "a": "First vector.", "b": "Second vector.", "use_clamp": "Clamps *Fac* to 0..1."}, outputs={"result": "The blended vector."}, related=["mix_color", "mix_float"])
node("rgb_ramp", "Turns a float into a color through a ramp.", "Looks *Fac* up in a color ramp (Houdini's ramp parameter: linear and constant bases exact, smooth bases as Catmull-Rom). The standard way to color a noise or a gradient.",
     params={"interpolate": "Interpolates between the ramp points (off: constant steps).", "fac": "Position in the ramp, 0 to 1.", "ramp": "The ramp: colors at positions from 0 to 1."},
     outputs={"color": "The color of the ramp.", "alpha": "The alpha of the ramp (always 1)."}, images=["rgb_ramp"], related=["noise_texture", "gradient_texture", "mix_color"])
node("float_curve", "Remaps a float through a curve.", "A curve over `min_x` to `max_x`, as a Houdini ramp.",
     params={"min_x": "Input value of the left end.", "max_x": "Input value of the right end.", "extrapolate": "Continues the curve beyond the ends.", "fac": "Blend with the input.", "value": "Value to remap.", "curve": "The curve."}, outputs={"value": "The remapped value."})
node("blackbody", "The color of a hot body of a temperature.", "RGB color of blackbody radiation (a light bulb, a flame), from *Temperature* in Kelvin.", params={"temperature": "Temperature in Kelvin."}, outputs={"color": "The color."}, related=["wavelength"])
node("wavelength", "The color of a wavelength of light.", "RGB color of a single wavelength.", params={"wavelength": "Wavelength in nanometers (380 to 780)."}, outputs={"color": "The color."}, related=["blackbody"])
node("combine_color", "Builds a color from three channels.", "In RGB, HSV or HSL.", params={"color_type": "`rgb`, `hsv` or `hsl`.", "r": "First channel: red, or hue.", "g": "Second channel: green, or saturation.", "b": "Third channel: blue, or value (HSV) / lightness (HSL)."}, outputs={"color": "The color."}, related=["separate_color"])
node("separate_color", "Splits a color into three channels.", "In RGB, HSV or HSL.", params={"color_type": "`rgb`, `hsv` or `hsl`.", "color": "Color to split."}, outputs={"r": "First channel: red, or hue.", "g": "Second channel: green, or saturation.", "b": "Third channel: blue, or value (HSV) / lightness (HSL)."}, related=["combine_color"])
node("combine_xyz", "Builds a vector from three floats.", "", params={"x": "X.", "y": "Y.", "z": "Z."}, outputs={"vector": "The vector."}, related=["separate_xyz"])
node("separate_xyz", "Splits a vector into three floats.", "", params={"vector": "Vector to split."}, outputs={"x": "X.", "y": "Y.", "z": "Z."}, related=["combine_xyz"])
node("rgb_to_bw", "Converts a color to a gray value (luminance).", "", params={"color": "Color to convert."}, outputs={"val": "The luminance."})
node("color", "A constant color.", "Outputs *Color*. Use it to share one color between several inputs.", params={"value": "The color."}, outputs={"color": "The color."}, related=["value"])
node("value", "A constant number.", "Outputs *Value*. Use it to share one number between several inputs.", params={"value": "The number."}, outputs={"value": "The number."}, related=["color"])

# ===================================================================================================== inputs
node("ambient_occlusion", "How much of the hemisphere above the point is open: occlusion by nearby geometry.",
     "Shoots rays in the hemisphere and measures how many are blocked within *Distance*. The result darkens creases and contacts. Wire the *Color* output to a shader's color; the *AO* output is the float mask.",
     params={"samples": "Number of rays per shading point.", "color": "Color the output is tinted with.", "distance": "Rays longer than this are not occluded.", "inside": "Measures the occlusion of the inside of the surface.",
             "only_local": "Only the object itself occludes."}, outputs={"color": "The occlusion times *Color*.", "ao": "The occlusion as a float."},
     karma="`kma_ao` is translated to this node (M04_karma_nodes).",
     tips=["Not verified on curved geometry: the only scene in the tests is a flat quad (white, nothing occludes it). On the shaderball the output was 1 everywhere, creases included (Distance 0.3 and 1, __Only Local__ off), so there is no picture of it. Not investigated."],
     related=["bevel"])
node("attribute", "Reads a geometry attribute (a primvar), a color or a float.", "Looks up a primvar by name on the mesh, the object or the instance (see the user guide for per-instance primvars).",
     params={"attribute": "Name of the primvar."}, outputs={"color": "As a color.", "vector": "As a vector.", "fac": "As a float.", "alpha": "Alpha, for a color with alpha."}, related=["vertex_color"])
node("bevel", "Rounds the edges in the shading normal, without changing the shape.", "Averages the normal of the surrounding geometry within *Radius*, so that sharp edges catch light as if they were bevelled.",
     params={"samples": "Rays per shading point.", "radius": "Radius of the rounding.", "normal": "Normal to bevel. Not wired: the surface normal."}, outputs={"bevel": "The bevelled normal."}, related=["ambient_occlusion"])
node("camera_info", "The camera's view of the point: view vector and distance.", "Outputs the view vector, the depth along the view axis and the distance to the camera.", outputs={"view_vector": "Vector from the camera to the point.", "view_z_depth": "Depth along the camera's view axis.", "view_distance": "Distance to the camera."})
node("fresnel", "How much a dielectric reflects at this angle of view: the Fresnel factor.", "Higher at grazing angles. Use it as the factor of a [Mix Shader|Node:vop/cycles_mix_closure] to layer a gloss over a base, as the picture does.",
     params={"normal": COMMON["normal"], "IOR": "Index of refraction."}, outputs={"fac": "The reflection factor."}, images=["fresnel"], related=["layer_weight", "mix_closure"])
node("geometry", "Position, normals, tangent and more of the point being shaded.", "The geometric data of the hit point. Wire an output to a color to see it (the normal picture does).",
     outputs={"position": "Position in world space.", "normal": "Interpolated shading normal.", "tangent": "Tangent (see the note on the Generated coordinate in the user guide).", "true_normal": "Geometric normal of the face.",
              "incoming": "Direction the ray came from.", "parametric": "Barycentric coordinates in the triangle.", "backfacing": "1 on the back side of the face.", "pointiness": "Convexity of the surface: around 0.5 on flat areas, higher on convex and lower on concave ones.",
              "random_per_island": "Random value per connected island of the mesh."}, images=["geometry_normal"], related=["texture_coordinate"])
node("hair_info", "Information about the strand being shaded.", "For curves: whether it is a strand, where along it the point is, its thickness and tangent normal.",
     outputs={"is_strand": "1 on curves.", "intercept": "Position along the strand, 0 at the root and 1 at the tip.", "size": "Thickness of the strand.", "thickness": "Thickness at the point.",
              "tangent_normal": "Normal across the strand.", "index": "Index of the strand."}, related=["principled_hair_bsdf"])
node("layer_weight", "Fresnel and facing weights for layering shaders.", "*Fresnel* is the dielectric reflection factor of *Blend*; *Facing* goes from 1 at the edge to 0 facing the viewer. Use them as the *Fac* of a Mix Shader.",
     params={"normal": COMMON["normal"], "blend": "Controls the transition of both outputs; 0.5 is the balanced default."}, outputs={"fresnel": "The Fresnel weight.", "facing": "The facing weight."}, images=["layer_weight"], related=["fresnel"])
node("light_path", "Which kind of ray is being shaded, and its depth.", "Flags that tell the shader what kind of ray hit it (camera, shadow, diffuse, glossy, ...) and the bounce counts. Use them to show a different look to the camera than to reflections.",
     outputs={"is_camera_ray": "1 for the first hit from the camera.", "is_shadow_ray": "1 for shadow rays.", "is_diffuse_ray": "1 for diffuse bounces.", "is_glossy_ray": "1 for glossy bounces.", "is_singular_ray": "1 for perfectly sharp reflection or refraction.",
              "is_reflection_ray": "1 for reflection rays.", "is_transmission_ray": "1 for transmission rays.", "is_volume_scatter_ray": "1 for volume scatter rays.", "ray_length": "Length of the ray.", "ray_depth": "Number of bounces.",
              "diffuse_depth": "Number of diffuse bounces.", "glossy_depth": "Number of glossy bounces.", "transparent_depth": "Number of transparency bounces.", "transmission_depth": "Number of transmission bounces."},
     karma="`rayswitch` of the Karma nodes is translated to the `is_camera_ray` family.")
node("object_info", "Information about the object being shaded.", "Position of the object, its random value and its indices. `color` and `alpha` are the object's color (display color).",
     outputs={"location": "Origin of the object in world space.", "color": "Color of the object.", "alpha": "Alpha of the object.", "object_index": "Index of the object.", "material_index": "Index of the material.", "random": "Random value per object."})
node("particle_info", "Information about the particle (instance) being shaded.", "For point instancers: the instance's index, age, size and velocity.",
     outputs={"index": "Index.", "random": "Random value per particle.", "age": "Age in frames.", "lifetime": "Lifetime in frames.", "location": "Position.", "size": "Size.", "velocity": "Velocity.", "angular_velocity": "Angular velocity."})
node("point_info", "Information about the point being shaded, for point clouds.", "Position, radius and random value of the point a point cloud's disc comes from.", outputs={"position": "Position of the point.", "radius": "Radius of the point.", "random": "Random value per point."})
node("tangent", "A tangent direction.", "Either radial around an axis or along a UV map.", params={"direction_type": "`radial` or `uv_map`.", "axis": "Axis of the `radial` direction.", "attribute": "UV map for `uv_map`."}, outputs={"tangent": "The tangent."})
node("texture_coordinate", "All the texture coordinates of the point.", "The coordinates textures can be driven by: *Generated* (0 to 1 across the bounding box), the surface normal, the UV, the object, camera and window space, and the reflection vector.",
     params={"from_dupli": "Uses the instancer's coordinate for instances.", "use_transform": "Transforms by the object's transform (object output)."},
     outputs={"generated": "Generated coordinate, 0 to 1 across the bounding box.", "normal": "Normal in object space.", "UV": "The UV map.", "object": "Position in object space.", "camera": "Position in camera space.", "window": "Screen position, 0 to 1.", "reflection": "Reflection vector."},
     images=["texture_coordinate"], related=["uvmap", "mapping"])
node("uvmap", "The coordinates of a UV map.", "Reads a primvar named by *Attribute* as UV. Wire it to the *Vector* of an Image Texture.", params={"attribute": "Name of the UV primvar, for example `st`.", "from_dupli": "Uses the instancer's UV."}, outputs={"UV": "The UV coordinate."},
     images=["uvmap"], related=["image_texture", "texture_coordinate"])
node("vertex_color", "Reads a color attribute.", "A color primvar by name (for example `displayColor`), with alpha.", params={"layer_name": "Name of the color primvar."}, outputs={"color": "The color.", "alpha": "The alpha."}, related=["attribute"])
node("volume_info", "Reads the grids of a volume at the point.", "Color, density, flame and temperature of the VDB grids of the volume being shaded.", outputs={"color": "Color grid.", "density": "Density grid.", "flame": "Flame grid.", "temperature": "Temperature grid."}, related=["principled_volume"])
node("wireframe", "Edges of the polygons as a mask.", "Gives 1 near polygon edges, within *Size*, 0 elsewhere. It works on the mesh Cycles renders: on a subdivided surface such as the shaderball the tessellation edges are everywhere and the mask is 1 over the whole surface (measured), so use it on plain polygon meshes.",
     params={"use_pixel_size": "Measures *Size* in pixels instead of scene units.", "size": "Thickness of the lines."}, outputs={"fac": "1 on the lines."}, )
