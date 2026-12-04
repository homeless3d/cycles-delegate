# AOVs, light path expressions, Cryptomatte and denoising (M7)

How `husk` and the delegate exchange render vars, what each Karma standard AOV becomes in Cycles, and what has no
equivalent. Every row was checked on Houdini 21 and 22 by the `M07_*` scenes; "Karma" columns are values measured with
Houdini 21's Karma on the same scene. Code: `src/delegate/aov.{h,cpp}` (mapping), `outputDriver.cpp` (reading the passes),
`session.cpp` (`syncAovBindings`: passes, Cryptomatte film settings, primvar AOV outputs), `renderBuffer.cpp`.

## What husk sends

One `HdRenderPassAovBinding` per `RenderVar` of the product, with a render buffer already allocated. The binding's
`aovName` is `driver:parameters:aov:name` (`driver:parameters:aov:husk:name` is also accepted by husk), and
`aovSettings` carries `sourceType` (`raw`, `lpe`, `primvar`, `intrinsic`), `sourceName`, `dataType`, and every
`driver:parameters:aov:*` attribute (`format`, `karma:filter`, `karma:cryptomatte`, ...). husk chooses the buffer's
format from `dataType`: `color4f`/`float4` = float32 x 4, `color3f`/`point3f`/`normal3f`/`vector3f`/`float3` = float32 x 3,
`float` = float32, `int` = int32. The file precision (`half`, `float`, `int`) is applied by husk when it writes the EXR,
one part (sub-image) per var named after the var, channels `<name>.R/G/B`, `.x/.y/.z` or `.Z` (husk's rules; `channel_prefix`
and `channel_lower_rgb` work). Houdini's own Karma Render Settings LOP authors the same attributes
(`husd/karmautils.py`: `_AOVS` is the list of standard AOVs).

`resolveAov()` maps the binding to Cycles passes by `sourceType` + `sourceName`; the Hydra names `color`, `depth`,
`normal`, `primId` (viewport, tests that bind them directly) keep working. Something Cycles cannot do leaves the buffer
at its clear value and prints **one warning per binding** to stderr (`hdHouCycles: warning: AOV 'x' is left empty: ...`;
husk does not print `TF_WARN`), approximations print `is approximate`.

## Standard AOVs

| Karma render var (sourceType, sourceName) | Cycles | Notes |
|---|---|---|
| `C` (lpe `C.*[LO]`), `color` | Combined | `C` is color4f with alpha |
| `depth` (raw `ray:hitPz`), `depth` | Depth | Z along the camera axis in stage units, 0 where nothing was hit |
| `P` (raw `ray:hitP`) | Position | world space, stage units; background 0 |
| `N` (raw `ray:hitN`), `normal` | Normal | world space shading normal, same convention as Karma (`M07_aov_basic`) |
| `UV` (raw `ray:hituv`) | UV | `(u, v, 0)` as Karma writes it (Cycles puts 1 in the third channel) |
| `primid`, `element` (raw `ray:primid`, `ray:element`) | AOV Output node + a face index on the mesh | the face inside the prim (0..3 on a four-face mesh, 0 on a single-face prim), as Karma 21 and 22 write it; `M07_aov_camera`. Curves, points and implicits are not numbered (0) |
| `hdprim` (raw `ray:hdprim`), Hydra's `primId` | Object ID | the prim's Hydra id, 0-based (`-1` where nothing was hit); see integer formats below. This is what `primid` meant before M7 closed its gaps |
| `instanceId` (raw `ray:hdinst`) | AOV Output node + an object attribute | the instance index inside its instancer, 0 for a prim that is not instanced (`M07_aov_camera`) |
| `motionvectors` (raw `ray:motionvector`) | Motion | pixels to the next frame `(dx, dy, 0)`, y up: identical to Karma on `M07_aov_motion`. With motion blur on (core patch [0007](../patches/cycles/0007-motion-pass-with-blur.patch)) the vector is the move over the whole shutter, as in Karma; without it, to the next frame. Scene `M07_motion_blur_vectors`, against Karma 22; with a shutter not centred on the frame Karma's vector is about 8 % shorter, cause not found. |
| `AO` (raw `AO`) | AO | Cycles' AO pass follows Karma's profile within 0.07 (`M07_aov_ao`) |
| `primarysamples` (intrinsic `ray:pixelsamples`) | Sample count | number of samples of the pixel (Cycles' adaptive count), not Karma's primary-ray count |
| `albedo` (lpe `CDA`), `C<RG>A`, `C<TG>A` | Diffuse / Glossy / Transmission colour | Cycles' value is the first-hit BSDF colour: the metal quad gives 0.9 where Karma gives 1.0 |
| any primvar (`primvar`, name) | AOV Output node in every material | `float`/`int` data become a value pass, everything else a colour pass (`M07_aov_primvar`, equals Karma). The materials are rebuilt when the set of primvar AOVs changes (a graph cannot take nodes after its first use) |
| `__name`, `__materialname`, `__assetname` (primvar) | Cryptomatte | see below |
| any other raw name (`raw`, e.g. `pyro_fire`) | AOV Output nodes the materials make | a value a material exports (Karma AOV 2.0 nodes); 0 where no material writes it, as in Karma. `float`/`int` data give a value pass, the rest a colour pass. Volume materials: each `aov:<name>` input of `kma_volume` is a volume AOV Output node (core patch [0014](../patches/cycles/0014-volume-aovs.patch)) that writes along the camera ray the value times the luminance of extinction x transmittance of each step: the opacity-composited, premultiplied value Karma writes (measured: a constant 1 through an absorbing box gives 1 - T, emission alone 0, the weight is the luminance of the per-channel opacity). The pyro shader's `aov_fire` / `aov_scatter`: `M05_pyro_aovs`. Overlapping volumes share each step's opacity in proportion to their extinction (`M05_volume_aov_overlap`). Surfaces: the `aov:<name>` inputs of the surface shader (a Karma Material Builder) write with the surface's opacity times the camera ray's throughput, through transparent surfaces; glass counts as opaque (core patch [0017](../patches/cycles/0017-aov-compositing.patch), `M07_karma_aov_surface`). Also with `cycles:shading_system osl` |
| `Ng` (raw `ray:hitNg`) | AOV Output node (Geometry, True Normal) | world space geometric normal, equal to Karma's (a tilted quad with its normals forced to +z: `Ng (-0.447, 0, 0.894)`, `N (0, 0, 1)`) |
| `P_camera` (`ray:hitP_camera`), `N_camera`, `Ng_camera` | derived from Position / Normal and the camera | camera space like Karma: x right, y up, z negative in front (`P_camera.z = -12` for a surface 12 units ahead). Done in the output driver with the camera the delegate applied (`HdHouCyclesSession::cameraFrame`) |
| `Facingratio_N`, `Facingratio_Ng` (`ray:hitN_facingratio`, `ray:hitNg_facingratio`) | derived | `abs(dot(normal, direction to the camera))` (0.9427 and 0.9518 on the tilted quad, as Karma) |
| `hitdist` (`ray:hitdist`), `rayorigin` (`ray:origin`), `raydirection` (`ray:direction`) | derived | of the camera ray through the pixel's hit: from the eye (orthographic: parallel to the axis, the origin on the camera plane). With depth of field the ray is still the pinhole's: Karma averages the lens samples, so its ray origin wanders about the eye by 0.05 and its hit and distance follow the surface, which is what Cycles' passes give too (`M07_aov_camera_dof`, f/8, focused, near and far surfaces, agree within that noise; pixels where the blur mixes two surfaces differ, both renderers average differently). Panoramic cameras: the ray starts at the eye and the camera space is USD's, as Karma writes it (`M07_aov_camera_pano`, a fisheye on a moved and turned camera; equirectangular and mirror ball use the same code and were not compared with Karma; before it `P_camera` and `N_camera` came out in Cycles' own panoramic axes). 0 where nothing was hit |
| `velocity` (`ray:velocity`) | object attributes + the hit position | how far the point under the pixel moves over the shutter (world, stage units), from the object's transform samples and, on meshes, the samples of its points: Karma writes exactly that (a quad turning 10 degrees per frame and quads whose right edge moves, subdivided or not, the same to 0.03; Karma 21 and 22, `M07_aov_velocity`). The material's AOV Output node applies (Dlast - Dfirst) to the hit position, D being the map from the pose at the frame to the pose at the shutter's ends. Each point's move (`hc_point_move`, last sample minus first) is added, taken from the prim's space to world space. The same for the curves (tubes, ribbons, cubic and linear, NURBS) and points (spheres and discs) that deform, `M07_aov_velocity_curves` (Karma 21, one frame shutter: a linear tube whose top moves 2 units and whose bottom stays gives 0.2 .. 1.8 along the tube; a cubic B-spline 0.1 .. 0.9; points 0.5 and 1). Like Karma's it is premultiplied by the pixel's coverage (a point that covers half the pixel gives half its move); 0 without motion blur as in Karma |
| `stat:cputime` (intrinsic) | sample count | approximate: Cycles does not time pixels, so the render's CPU seconds (wall time x the session's `threads`, or the machine's cores when it is 0) are shared out by each pixel's sample count |
| Others: `near`, `far`, `mask`, `hitstack`, `flags`, `contribution`, `time` (`ray:time`), `dPdz`, `uvw`, `materialid`, `objectid`, `backface`, `subdid`, `hitN_facing`, `stat:indirectraycount`, `oraclevariance`, outline AOVs | none | left empty with a warning. Measured with Karma: `ray:time` is a random shutter time per sample, `ray:objectid` a hash, `ray:dPdz`, `ray:materialid` and `ray:backface` are 0 on the probe scene, `stat:indirectraycount` is about 1 everywhere |

Integer data (ids, sample counts): when the var's `driver:parameters:aov:format` is `int`/`uint*` the buffer stays int32
and husk writes unsigned integers (`M07_multichannel_exr`). Every other format (Houdini's own vars use `float`) gets a
float32 buffer holding the same numbers, because husk reads the buffer as floats then.

## Light path expressions

Karma's `lpe` render vars map to Cycles' light passes. Karma's LPEs include the surface colour, so the passes are read
with `include_albedo` (light x colour). Anything that sums direct and indirect adds the two passes.

| LPE | Cycles | Check |
|---|---|---|
| `C.*[LO]`, `C.*L`, `C<R.>.*L` | Combined | `M07_lpe` |
| `C<RD>L` / `C<RD>.+L` / `C<RD>.*L` | Diffuse direct / indirect / both | `M07_lpe`: direct 0.330 (Karma 0.330), indirect red bounce (Karma 0.039, 0.005, 0.005 against ours 0.049, 0.007, 0.007) |
| `C<RG>L` / `.+L` / `.*L`, `C<RS>...` | Glossy direct / indirect / both | metal quad: direct 0.411 (Karma 0.399) |
| `C<TD>`, `C<TG>`, `C<TS>` + `L` forms | Transmission direct / indirect / both | diffuse and glossy transmission are not separated (a note is printed for `<TD>`/`<TS>`) |
| `CV`, `CV.+L`, `CV.*L` forms | Volume direct / indirect / both | no colour pass for volumes; untested |
| `CO`, `C.*O`, `C.+O` | Emission of geometry (see `CL`) | exact for direct emission (`M07_lpe`: (1, 0.5, 0.25) = Karma; the lights are no longer in it, `M07_visible_lights_emissive`). Cycles' pass has no emission seen through a bounce (Karma's `C.*O` has a little on a floor lit by an emitter) |
| `CDA`, `C<RG>A`, `C<TG>A` | Diffuse / glossy / transmission colour | see above |
| `C.*<L.'tag'>` | Combined of the light group `tag` | see below |
| `CL` (visible lights) | Emission minus the emission of geometry | the lights the camera sees with Visible to Camera (8.0, Karma 7.8). Karma keeps emissive geometry under `C.*O`, not in `CL`: Cycles' emission pass holds both, so while a `CL` or `C.*O` var is bound every object without a light group of its own gets the group `__hc_geometry` and the emission pass of that group is the geometry's (`CL` is the total minus it, `C.*O` is it). Equal to Karma 21 on `M07_visible_lights_emissive` (rect light 8 in `CL` and 0 in `C.*O`, emissive sphere (4, 2, 1) the other way round). Emissive geometry that has a light group of its own stays in `CL` and out of `C.*O` |
| `C<TD>.*L` (Karma's `sss`) | Diffuse direct + indirect times the subsurface weight | **approximate**: Cycles has no SSS pass, so the diffuse light is masked with an AOV Output node that every material writes (the `subsurface` weight of its Principled BSDF, a link or a value; 1 for a Subsurface Scattering node). Pixels shared with other materials get the mask's coverage. Cycles' Principled SSS is dimmer than Karma's in green and blue (0.75, 0.32, 0.23 against 0.79, 0.45, 0.29) |
| `C<...'coat'>.*L` (Karma's `coat`) | Glossy direct + indirect times the coat weight | **approximate**, the same mask for the coat: the base specular is inside the glossy pass (0.079 against Karma's 0.016 on a coated sphere with the default specular) |
| `holdouts;shadow;<expr>` (Karma's `holdout_shadow` render var of the Background Plate LOP, `holdouts;shadow;CDL`) | Shadow catcher pass: `1 - ratio`, the ratio averaged to grey and clamped to 0..1 (0 unshadowed) | `M09_shadow_catcher`, `M09_background_plate`. **Approximate**, a note is printed once per binding: Cycles' ratio is all the light the catcher loses, not only direct light (under a ball Karma 0.42, Cycles 0.41 to 0.45; lit ground Karma 0.01, Cycles 0). Filled only for objects with Holdout Mode *Shadow Catcher*; a Matte has no shadow AOV |
| `holdout;<expr>`, `holdouts;<expr>` (Karma's `holdout;C.*[LO]`, `holdouts;CD.+L` and so on; the two names measure the same) | The light of a Matte or a Shadow Catcher as if it were not one, only on the pixels where it is the first hit, and its coverage in the alpha: `PASS_HOLDOUT*` (core patch [0011](../patches/cycles/0011-holdout-passes.patch)), for the beauty and the direct and indirect diffuse, glossy and transmission. On the ground of `M09_holdout_passes` it is the plain pass of the same ground with no holdout, within 0.002; plain vars stay 0 there and the objects are unchanged. No light groups. A holdout path only goes on shading while one of these is bound, so there is no cost otherwise | `M09_holdout_passes` |
| `C<RD><L.'tag'>`, `C<RG><L.'tag'>`, `C<TG><L.'tag'>`, `CV<L.'tag'>`, with `.+` for indirect | The closure pass of one light group (core patch [0009](../patches/cycles/0009-lightgroups-on-closure-passes.patch)). The groups add up to the plain pass exactly. Against Karma 22 in [M07_lightgroup_closures](../tests/scenes/M07_lightgroup_closures/). |
| `unoccluded;<expr>` | The pass of `<expr>` plus the light its shadow rays lost to something opaque (core patch [0005](../patches/cycles/0005-blocked-light-passes.patch), passes `PASS_BLOCKED*`), for the beauty and the direct and indirect diffuse, glossy and transmission light. Light partly lost through a transparent surface is not counted. Matches Karma 22 in [M07_unoccluded](../tests/scenes/M07_unoccluded/). |
| `shadow;<expr>` | `1 - <expr> / unoccluded;<expr>` per channel, as Karma measures it, from the same passes. Matches Karma 22 in M07_unoccluded. |
| `!C<TG>*B`, anything else | none | left empty, warned once |

## Light groups

Cycles splits only the combined image by light group. A light is in a group through `inputs:cycles:light:lightgroup`
(alias `inputs:karma:light:lpetag`, which Houdini's Standard AOVs use to build the per-light vars `<name>_<tag>`); emissive
geometry through the primvar `primvars:cycles:object:lightgroup` (alias `primvars:karma:object:lpetag`); a dome light puts the
background in its group. Both names are in the Light and Geometry folders of the Cycles UI (`HdHouCyclesPlugin_Light.ds`,
`_Geometry.ds`). `M07_aov_lightgroups`: key 0.108 and fill 0.247 against Karma's 0.106 and 0.243; the groups plus the glow
group add up to the beauty. Karma only tags real mesh lights, Cycles tags any emissive object; a light group for the
per-light variants of the other LPEs (`C<RD><L.'key'>`) does not exist in Cycles.

## Cryptomatte

- **IDs.** Cycles hashes the object name (we name objects by prim path, as Karma does) and the shader name (the material
  prim path) with MurmurHash3_32 and converts it to float exactly as the Cryptomatte specification does. The values
  equal Karma's: `/World/objA` is `5d4ade95`, id 913642829232734208.0 (`M07_cryptomatte` compares them, and the
  manifest, with values measured in Karma).
- **Layers.** husk only writes the ranked layers for Karma's own delegate; for any other it writes the vars it is
  given. So the layers are ordinary render vars with the raw source `cryptomatte:object` or `cryptomatte:material`
  (`cryptomatte:asset` reads the constant string primvar `primvars:__assetname`: objects with it share an asset id, objects without it have no entry, as Karma writes it), dataType `color4f`, format `color4f`
  (32 bit: the ids are float bit patterns) and a name that ends in the layer number: `CryptoObject00`, `CryptoObject01`, ...
  Each holds (id, coverage, id, coverage). Add `channel_lower_rgb` to get `.r .g .b .a` as the specification wants.
- **Preview.** Karma's Cryptomatte render vars (primvar `__name`, `__materialname`, float3, `cryptomatte` true) are filled
  with the preview colour: the coverage-weighted colour of the two biggest ids, from the hash bytes as Karma does
  (red = hash / 2^32, green and blue from the hash shifted by 8 and 16 bits). Checked against the values Karma writes.
- **Depth.** `driver:parameters:aov:cycles:cryptomatterank` (alias `...:karma:cryptomatterank`, default 6) ids per pixel; a
  layer is two ids. The film is set to the largest number of layers any Cryptomatte var needs; accurate mode is on.
- **Instances.** `cryptomatteName` in [objectSet.cpp](../src/delegate/objectSet.cpp): the prototype's scene path for a point instancer, the first instance's for native instances, as Karma 22 writes them; all instances of a prototype share the id (`M07_cryptomatte_instances`).
- **Manifest.** The delegate adds the Cryptomatte header attributes to its render statistics, which husk copies into the
  EXR header: `cryptomatte/<key>/name`, `hash`, `conversion`, `manifest` for `CryptoObject` and `CryptoMaterial`
  (`<key>` is the first seven hex digits of the hash of the layer name: `3ae39a5` and `be359d6`, the keys Karma uses).
  They are written on the first part of the file (`C`), not on each layer part. `driver:parameters:aov:cycles:cryptomattesidecar`
  (alias `...:karma:cryptomattesidecar`) also writes the manifest as a JSON file when the render ends; the path is used as
  given (relative to the working directory). That file is not tested by a scene (checked by hand).
- **Verified with independent readers** (`M07_cryptomatte`): `tests/lib/cryptoverify.py` reads the file as the Cryptomatte 1.2.0
  specification describes it and checks every pixel (metadata keys and values, MurmurHash3 of every manifest name, the id of
  every pixel in the manifest, 32-bit float `r g b a` layers, coverage sorted and adding up to 1, equal to the beauty's alpha), and
  `tests/run_blender_crypto.sh` makes **Blender 5.2.2** (headless) extract mattes with its own Cryptomatte compositor node from the
  same file: `/World/objA`, `objB`, `objC` and both materials come out as the expected 1 / 0.5 / 0 along a scanline
  (pixel 12 is half A, half B). Nuke: a matte taken from `M07_cryptomatte`, the user, by hand, on 2026-11-09, works (not repeated since the asset layers were added; Blender reads those). Not tried: Fusion, After Effects and Blender's *Pick* (clicking in the viewer), which need
  an interactive session, and Fusion is not installed here. What is checked instead (spec reader, Blender's node on the object, material and asset layers) says the
  layers, ids, coverage and names follow the specification; what Fusion's plugin does with a multi-part file whose manifest is only on the first part cannot be
  known without Fusion. The header attributes are on the first part of the multi-part file (husk writes them there): Blender
  does not need them (it hashes the names itself), a reader that looks for them next to the layers will not find them.
- Asset ids come from `primvars:__assetname` (`M07_cryptomatte`, Karma 21: the manifest has only the named assets, the others have id 0 and coverage 0, which the delegate does by clearing the slots that hold the hash of the empty name, so a slot between two others can be empty). A USD `assetInfo` / component kind gives no asset in Karma, nor here.
- Not done: the ranked layers appearing automatically from the single Karma var.

## Denoising

OpenImageDenoise through Cycles' integrator: `cycles:denoise` (bool, default off), `cycles:denoise_start_sample`,
`cycles:denoise_use_albedo`, `cycles:denoise_use_normals` (both on by default), `cycles:denoise_prefilter`
(`none`/`fast`/`accurate`). Karma's `karma:global:imagefilter` is read as an alias: a `denoise` filter (single
`["denoise",{...}]` or a list of filters) switches denoising on with its `use_albedo_input` / `use_n_input`; `engine: optix`
runs OIDN with a warning; an `ocio` filter is ignored (husk colour-manages the image itself); other filters warn that they
have no equivalent. husk does not run Karma's image filters (they belong to Karma's delegate), so a filter on the Render
Settings prim is applied once, by the delegate. `M07_denoise`: noise (mean second difference over the mean) 0.154 -> 0.026,
mean 4.361 -> 4.346 (0.35 %); with and without guiding passes, with the `cycles:` names and the Karma filter string.
The start sample only delays denoising of progressive renders: the final image is always denoised. CPU only; no OptiX.
`cycles:denoise_quality` (`high` default, `balanced`, `fast`) is OIDN's quality level, and the render var attribute `driver:parameters:aov:cycles:denoise` (Aov folder of the Render Var LOP, on by default) lets one AOV opt out of denoising (`M07_denoise_aov`: the beauty 0.15 -> 0.026 noise while the diffuse AOV keeps 0.154). The albedo and normal guiding passes are `cycles:denoise_use_albedo` / `cycles:denoise_use_normals` (Render Settings, Denoising); they are not written to the image.
Cycles denoises the passes it marks as denoisable (the combined image; the other AOVs are read as they are); the guiding passes are not written to the AOVs.

## Holdouts, shadow catcher and the utility AOVs

- The beauty needs no special handling: reading `combined` returns the image without the catcher (alpha 0 on it). A
  combined pass with a light group is not redirected and still contains the catcher.
- A **Matte** (`use_holdout`) and a **Shadow Catcher** keep `depth`, `N` and the ids, as Karma does (for a Matte, since
  core patch 0006). The other objects' passes are right in both modes.
- `cycles:shadow_catcher_alpha` (Render Settings, Image) puts the shadow in the alpha of the catcher
  (`1 - average(ratio)`); off by default, as Karma's.
- `holdout;<expr>` and `holdouts;<expr>` give the holdout's own light (core patch 0011, in the LPE table above).
- Denoising with a catcher runs; the image was not judged. A catcher under several light groups was not tested.
- Per-instance light groups: `cycles:object:lightgroup` / `karma:object:lpetag` on a PointInstancer's primvars or on a
  native instance root set the group of that instance (`M09_native_instance_props`; Cycles only: Karma tags real mesh
  lights only).
- The Cryptomatte name of an instance is the prototype's path: `GetScenePrimPath(rprim, instanceIndex)` returns the
  prototype for every index in husk 22, so the per-instance names the design hoped for are not available.

## Not supported

- Deep images and checkpoints (`karma:deep` products, `karma:checkpoint`): Cycles has no deep output, and husk
  only reads them from Karma. Not implemented, no warning because nothing reaches the delegate.
- `HdRenderSettings` / render products as Hydra prims: the delegate does not declare the `renderSettings` bprim; husk
  sends the settings by name, as `docs/render_settings.md` describes. Nothing in M7 needs the product list.
- `HdHouCyclesPlugin_Product.ds`: the generator writes a file for every group with settings, and no Cycles setting lives
  on a render product (husk writes the files), so there is none. The Aov, Light and Geometry folders exist and are
  checked on the Render Var, Light and Render Geometry Settings LOPs.
- Looked at in the Solaris GUI by the user, by hand, on 2026-11-09: no problem found. No automatic check.
