# Render settings accepted by the delegate

`husk` (and Solaris) hand every attribute of the `RenderSettings` prim to the delegate **by name** (`samples`,
`cycles:samples`, `karma:global:pixelfilter`, ...), after the ones Houdini adds itself. Names the delegate does not
know are ignored and do not restart the render. When two names feed the same value, the highest priority wins
regardless of arrival order: **P3** = plain / `cycles:` name, **P2** = Karma setting with the same meaning,
**P1** = Karma setting that only approximates it. Setting `HD_HOUCYCLES_LOG_SETTINGS=1` prints every setting husk
sends. Changing any recognised setting restarts the render (tested mid-render: `M08_restart_settings`).

Values not given keep these defaults: adaptive sampling on, threshold 0.01, seed 0, bounces 7 each (total 7),
clamp direct 0 (off), clamp indirect 10, caustics on, box filter of width 1 pixel.

## Sampling

| Setting (priority) | Type | Effect |
|---|---|---|
| `samples`, `cycles:samples` (P3); `karma:object:varianceaa_maxsamples` (P2); `karma:global:samplesperpixel` (P1) | int | Maximum samples per pixel. |
| `cycles:noise_threshold`, `cycles:adaptive_threshold` (P3); `karma:object:varianceaa_thresh` (P2) | float | Adaptive sampling noise threshold. Lower = more samples. |
| `cycles:adaptive_sampling` (P3) | bool | Switches adaptive sampling off (render exactly `samples`). |
| `karma:global:convergence_mode` (P1) | token | Anything but `Variance` switches adaptive sampling off. |
| `cycles:min_samples`, `cycles:adaptive_min_samples` (P3); `karma:object:varianceaa_minsamples` (P2) | int | Minimum samples before adaptive sampling may stop a pixel. |
| `cycles:time_limit` | float | Seconds; the render ends when reached even if `samples` is not (0 = no limit). |
| `cycles:seed` (P3); `randomseed`, `karma:global:randomseed` (P2) | int | Noise pattern seed. Same seed = same image. |

Not mapped: `karma:global:pathtracedsamples` (Karma's secondary-ray sample count has no Cycles equivalent).

## Light paths

| Setting | Type | Effect |
|---|---|---|
| `cycles:max_bounces` | int | Total bounce limit. Without it the total is the largest per-type limit. |
| `cycles:max_diffuse_bounces` (P3); `karma:object:diffuselimit` (P2) | int | Diffuse bounces. |
| `cycles:max_glossy_bounces` (P3); `karma:object:reflectlimit` (P2) | int | Glossy (reflection) bounces. |
| `cycles:max_transmission_bounces` (P3); `karma:object:refractlimit` (P2) | int | Transmission (refraction) bounces. |
| `cycles:max_volume_bounces` (P3); `karma:object:volumelimit` (P2) | int | Volume scattering bounces. Default 0, as Karma's Volume Limit: volumes are lit by direct light only (measured: a white slab under a dome is 0.3 with 0, 0.8 with 6 bounces, in both renderers). Raise it for clouds and white smoke. |
| `cycles:max_transparent_bounces` | int | Transparent layers a ray may pass (N allows N+1). No Karma equivalent. |
| `cycles:clamp_direct` (P3); `karma:global:colorlimit` (P2) | float | Clamps the value of one direct-light sample (0 = off). |
| `cycles:clamp_indirect` (P3); `karma:global:colorlimitindirect` (P2) | float | Same for indirect light (default 10). |
| `karma:global:colorlimitindlinked` | bool | If true and a direct limit is set, indirect uses the same value. |
| `cycles:caustics_reflective`, `cycles:caustics_refractive` (P3); `karma:object:causticsenable` (P1, both) | bool | Reflective / refractive caustics. |
| `cycles:filter_glossy` | float | Glossy filtering (blur of sharp glossy paths to reduce noise). |
| `cycles:light_tree` | bool | Cycles' light tree (default on): the light a surface samples is picked by its distance, orientation and power, which keeps the noise down with many lights. Off picks lights by power alone (for comparisons). Rays that hit lights (MIS) find them through a hierarchy of the lights' boxes either way, once there are 16 or more (core patch 0051). |

Karma's `ssslimit` and `screendoorlimit` are not mapped. Karma's limits are per-object defaults in Karma; here they are
global. Note: Karma counts light from emissive geometry as an indirect bounce, Cycles as direct light, so a furnace
test differs by one bounce (see `M08_bounces`).

`cycles:sky_atmosphere_resolution` (int, default 512, Volumes folder): rows of the latitude-longitude image that Karma's Sky
Atmosphere is computed into ([features.md](features.md), `M03_sky_atmosphere`). The scattering orders of the atmosphere
follow the `primvars:karma:object:volumelimit` of its own prim, not the render setting above.

## Pixel filter

| Setting | Type | Effect |
|---|---|---|
| `cycles:pixel_filter` (P3): `box`, `gaussian`, `blackman_harris`; `karma:global:pixelfilter` (P2): `box`, `gauss`, `blackman`, `mitchell` | token | Filter type. Karma's names are converted (table below). With neither the delegate uses a box of width 1 (Karma's own default is a Gaussian of size 2). |
| `cycles:filter_width` (P3); `karma:global:pixelfiltersize` (P2) | float | Width in pixels. `cycles:filter_width` is Cycles' own width (for Blackman-Harris its radius); Karma's size is converted. A Karma filter without a size has Karma's default, 2. |

**Calibrated with Karma** (`M08_filter_profile`): Karma spreads the samples of a pixel with the filter's distribution, as Cycles does, so
the step response of an edge (four edges inside one pixel give the profile every quarter pixel) is directly comparable. Karma 21's
profiles, fitted with Cycles' filters (RMS of 0.0005 to 0.002) and checked against the delegate (mean difference 0.0000 to 0.0018, at most 0.016 per pixel):

| Karma (`pixelfilter`, size S) | Cycles | Width |
|---|---|---|
| `box` | box | S |
| `gauss` (sigma = S / 4) | gaussian | S |
| `blackman` | blackman_harris | S / 2 (Cycles' width is its radius) |
| `mitchell` (has negative lobes, which Cycles' filters cannot have) | gaussian | 0.43 S |

Karma 22: pending (the comparison page renders the scene with it; Houdini 22 was not run for this change). **Measuring Karma's
edges needs `driver:parameters:aov:husk:multiSampled = 1` on the render var**: without it Karma resolves the AOV with one sample
per pixel and an edge has no antialiasing at all, whatever the filter says (husk sets it only for LPE sources; see `docs/lessons.md`).

## Denoising

| Setting | Type | Effect |
|---|---|---|
| `cycles:denoise` (P3); `karma:global:imagefilter` (P2) | bool / JSON string | Denoise with Open Image Denoise. The Karma setting is a JSON list of image filters; a `denoise` filter switches it on and carries `use_albedo_input` / `use_n_input` (see [aovs.md](aovs.md)). Default off. |
| `cycles:denoise_start_sample` (P3) | int | Progressive renders start denoising here; the final image is always denoised. |
| `cycles:denoise_use_albedo`, `cycles:denoise_use_normals` (P3) | bool | Guiding passes, both on by default. |
| `cycles:denoise_prefilter` (P3) | token | `none`, `fast`, `accurate` (default). |
| `cycles:denoise_quality` (P3) | token | OIDN quality: `high` (default), `balanced`, `fast`. |

Other M7 attributes live on render vars and lights, not on the Render Settings prim:
`driver:parameters:aov:cycles:denoise` (bool, default on: 0 leaves that AOV noisy when the render is denoised),
`driver:parameters:aov:cycles:cryptomatterank` and `...:cryptomattesidecar` (aliases `...:karma:...`) on a Cryptomatte
render var, `inputs:cycles:light:lightgroup` (alias `inputs:karma:light:lpetag`) on lights and
`primvars:cycles:object:lightgroup` (alias `primvars:karma:object:lpetag`) on geometry. See [aovs.md](aovs.md).

## Colour management

No setting. The delegate renders scene-referred **linear Rec.709** and hands the buffers to Hydra untouched; `husk`
applies OCIO when writing (`--ocio`, on by default) and tags the file (`Linear Rec.709 (sRGB)` in Houdini 21,
`lin_rec709` in 22), exactly as for Karma, and Solaris' viewport applies the display transform. Texture decoding is
per texture (`sourceColorSpace`: `sRGB`, `raw`, `auto`) in the material code. Writing ACEScg or another working space
from the delegate would double-transform under husk's OCIO, so it is deliberately not offered. Cycles' own OCIO
(film view transform) is not used.

## Caustics and transmissive surfaces

**Caustics are off unless asked for, as in Karma** (`karma:object:causticsenable`, `cycles:caustics_reflective`, `cycles:caustics_refractive`). Blender's Cycles has them on. Without refractive caustics a transmissive surface lets light through untouched, tinted by its colour: no dark shadow under a clear ball, as in Karma. The delegate adds that to the material (a Transparent BSDF for shadow rays and rays from diffuse surfaces), so turning refractive caustics on rebuilds the materials. Compared with Karma 22 in [M08_light_paths](../tests/scenes/M08_light_paths/). With caustics on Karma's caustic is brighter (2.6 against 1.8 in that scene), not explained. Without reflective caustics hair gives
nothing to rays from diffuse surfaces, as in Karma (the skin under fur gets no light scattered by the strands; Cycles' own hair closures
ignore the switch, so the delegate weights them down in the material and rebuilds the materials when the switch changes):
[M09_hair_caustics](../tests/scenes/M09_hair_caustics/).

`karma:object:refractlimit` N lets N + 1 transmissions through (measured: 1 passes the two surfaces of a ball, not three panes), and `cycles:max_transmission_bounces` counts them itself. Bounce limits per object: `primvars:karma:object:diffuselimit`, `reflectlimit`, `refractlimit` or `primvars:cycles:object:max_*_bounces` (core patch [0010](../patches/cycles/0010-object-bounce-limits.patch), [M08_object_limits](../tests/scenes/M08_object_limits/), the diffuse one against Karma 21). `karma:object:volumelimit` is global only.

## Device, tiles, texture cache (read when the session is created; later changes are ignored)

| Setting | Type | Effect |
|---|---|---|
| `cycles:device` or `device` | token | `cpu` (default), `auto`, `gpu`, `cuda`, and `optix` in a build with it. A device that does not work gives a warning on stderr and falls back to the CPU; `auto` falls back silently. `CYCLES_DEVICE` in the environment beats the scene. See [gpu.md](gpu.md). |
| `cycles:shading_system` | token | `svm` (default) or `osl`: needed for shaders written in OSL and the MaterialX nodes that go through MaterialXGenOsl. CPU only: a GPU device falls back to the CPU with a warning on stderr. `CYCLES_SHADING_SYSTEM` in the environment overrides it. Read when the renderer starts. See [osl.md](osl.md). |
| `cycles:gpus` | string | `all` (default), `first`, or indices such as `0,1`. `CYCLES_GPUS` in the environment beats the scene. |
| `cycles:gpu_memory_limit` | int | Megabytes of each GPU Cycles may fill before moving data to host memory; 0 = all. |
| `threads` | int | CPU threads (0 = all). |
| `cycles:tile_size` | int | Tile size in pixels, 0 = automatic (default). |
| `cycles:texture_limit` | int | Cycles' texture size limit (0 = none). |

Persistent data: the Cycles scene lives as long as the Hydra render index, so nothing is rebuilt between frames inside
one process; there is nothing to configure. Tiles/progressive: rendering is progressive over the whole frame (viewport
refinement); `karma:global:bucketsize` is not mapped.

## Default surface

| Attribute | Type | Meaning |
|---|---|---|
| `cycles:match_karma_default_shader` | bool, on | Match Karma Default Shader: surface of geometry without a material (and of a material whose surface cannot be translated). On: Karma's default surface, a Lambert diffuse of 0.4 x `displayColor` (white without one) plus a colourless Phong lobe (exponent 5), calibrated on Karma 22 (karma_parity.md). Off: the delegate's surface up to 1.14, a plain diffuse of `displayColor` (0.8 grey without one), about 2.5 times brighter. A change re-builds the default surfaces and the materials; geometry lights without a material take it at their next sync. |

## Shadow catcher (M9)

| Attribute | Type | Meaning |
|---|---|---|
| `cycles:shadow_catcher_alpha` | bool, off | Shadow catchers (Holdout Mode *Shadow Catcher*) also put their shadow in the alpha of the image, with `Film::use_approximate_shadow_catcher` (alpha of the catcher `1 - average(ratio)`). Off keeps alpha 0 on the catcher, as Karma's. Karma has no equivalent switch (its documented "Add Holdout Shadows To Beauty" does not exist on the 22.0.466 Render Settings LOP). |

Karma's `karma:global:use_background`, `background_iprfilter` (Background Plate LOP) are accepted and have no effect:
the plate is composited by Karma's IPR filter. `karma:global:bgoccludeshadow` showed no effect in Karma either and is not
read. Holdout Mode itself is a per-object attribute (`primvars:cycles:object:holdout_mode`), see
[houdini_integration.md](houdini_integration.md).

## Default geometry settings and Override Object Settings

| Setting | Type | Meaning |
|---|---|---|
| `karma:object:*` (the Karma tab's geometry folders; the Karma Render Settings LOP authors about 30 by default) | as on objects, or the menu label as a token | The value of every object that does not author `primvars:karma:object:<name>` (or the Cycles name) itself, as in Karma. Menu labels (`"Matte"`, `"Flat Ribbons"`, `"Discs"`) are Karma's integers; other spellings are ignored, as in Karma. `rendervisibility` there is ignored, as in Karma. |
| `cycles:override_object` (P3); `karma:global:overrideobject` (P2) | string | Houdini pattern of property names (`holdoutmode`, `*style`, `*,^holdoutmode`) whose settings value overrides every object's own. A pattern matching `rendermask` or `visibilitymask` (`*`, `r*`, `vis*`) makes every object visible to all rays, as in Karma. |

Measured with Karma 22 and read for every per-object property the delegate knows (holdout, curve and point settings, motion blur,
displacement, light group, volume settings, bounce limits). Details: M9_notes_settings.md;
scenes `M09_overrideobject` and `M09_settings_layers`.

## Other settings the delegate already read (M1, M6)

`stageMetersPerUnit` (always sent by husk), `disableMotionBlur`, `karma:global:image_blur`, `disableDepthOfField`,
`instantaneousShutter`, `shutter:open`, `shutter:close`, `houdini:fps`, `dataWindowNDC`, `aspectRatioConformPolicy`, `cycles:camera:*` (panoramic
lenses, bokeh, shutter curve, rolling shutter).

## Render statistics

`GetRenderStats()` returns `percentDone`, `numCompletedSamples`, `totalSamples`, `renderTime` and `totalTime` (seconds),
`renderStatus`, `converged`, `device` and, on one device, `peakMemory` and `totalMemory` (bytes Cycles has allocated). husk stores them
in the EXR header (they are what `M08_samples_noise` reads). Houdini's own statistics (the Solaris viewport's overlay and the
Render Stats panel) read keys of their own, which the delegate also gives: `fractionDone` (0..1), `totalClockTime` (seconds,
the render time), `rendererStage` (`Rendering` / `Done`), `renderProgressAnnotation` (`Sample 12 of 64`) and
`renderStatsAnnotation` (the device). Not given: `activeBuckets` (Cycles has no buckets) and `huskErrorStatus`.

In the viewport the elapsed time and the progress annotation are drawn in the top right corner, under the renderer menu
(it is not tied to `hou.SceneViewer.showRenderStats`); before these keys were added the corner was empty. Checked with
`tests/run_viewport_test.sh` (Houdini 21, headless weston): a grab of the viewport has no text there without the keys and about 480 pixels of it with them.
