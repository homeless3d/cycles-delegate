# GPU rendering

Cycles renders on NVIDIA GPUs through CUDA (Linux, Houdini 21 and 22), and through OptiX in a build that opts in with `CYCLES_OPTIX=on`. AMD (HIP) and Intel (oneAPI) are not built.

## Cycles CPU and Cycles GPU

The library registers two renderers, as Karma does with Karma CPU and Karma XPU. Both are listed in the Solaris viewport menu, the USD Render ROP and `husk --list-renderers`:

| Renderer | Id | `cycles:device` | `cycles:samples` when not authored |
|---|---|---|---|
| Cycles CPU | `HdHouCyclesPlugin` | `cpu` | 1024 in `husk` (Cycles' own default), 128 in the viewport (its `.ds`) |
| Cycles GPU | `HdHouCyclesGPUPlugin` | `gpu` | 512, in `husk` and in the viewport |

The id `HdHouCyclesPlugin` is the old one, so scenes and scripts that name it keep working. The label changed from Cycles to Cycles CPU.

What is authored always wins: `cycles:device`, `device`, `cycles:samples`, `samples` or the Karma names in the scene or in the viewport options, and a setting that arrives after the delegate exists. So Cycles CPU with `cycles:device` `gpu` renders on the GPU, and Cycles GPU with `cpu` on the CPU, silently. `CYCLES_DEVICE` beats all of them. The defaults are the `variants` of `src/houdini/settings.json`; `tools/gen_settings_ds.py` writes them to each renderer's `_Viewport.ds` and to `src/delegate/variantDefaults.gen.h`. Check: `M08_renderer_variants`.

Why these defaults and not others, measured on Houdini 21, on one NVIDIA card. 1024 x 1024, adaptive sampling at its 0.01 threshold, wall clock of husk including about 2 s of startup, RMS difference against 4096 samples without adaptive sampling:

| Samples | `M04_sss` | `M05_vdb_density` | `M02_curves` |
|---|---|---|---|
| 64 | 2.8 s, 0.00521 | 4.3 s, 0.00603 | 2.8 s, 0.00078 |
| 128 | 3.0 s, 0.00388 | 4.7 s, 0.00443 | 2.8 s, 0.00067 |
| 256 | 3.0 s, 0.00273 | 5.2 s, 0.00339 | 2.8 s, 0.00065 |
| **512** | 3.2 s, 0.00207 | 5.8 s, 0.00305 | 3.0 s, 0.00065 |
| 1024 | 3.7 s, 0.00178 | 6.1 s, 0.00301 | 3.0 s, 0.00065 |
| 4096 | 4.8 s, 0.00156 | 6.5 s, 0.00284 | 3.2 s, 0.00064 |

From 128 to 512 the error falls by 25 to 45 % on the two harder scenes for about a second more. Past 512 the threshold decides, so more samples buy little. These are three small scenes, so a heavy scene will cost more.

Everything else is the same on both, on purpose:
- **Karma XPU is the model:** its `BRAY_HdKarmaXPU_Viewport.ds` differs from Karma CPU's only in the engine. Pixel samples, limits, filters and denoising are the same values.
- **Light paths, clamps and caustics** stay equal so that the two entries give the same image (`M08_gpu_parity`).
- **The denoiser** stays off, as in Karma's two viewport files. It would change the image, and here it runs on the CPU anyway.
- **Tiles** stay on Cycles' automatic size: at 2048 x 2048 an explicit `cycles:tile_size` of 2048 took 5.3 s against 5.2 s for the default. A `cycles:tile_size` of 512 on the GPU made `husk` crash at that resolution, in 1.13.0 as well: not understood, and not a default of either entry.
- **Memory:** `cycles:gpus` `all` and no `cycles:gpu_memory_limit`, as before. A busy GPU is already handled (below).

## Using it

Set `cycles:device` on the Render Settings LOP (folder *Cycles*, category *Device*) or in the USD `RenderSettings` prim:

| Value | Meaning |
|---|---|
| `cpu` | The CPU (default of Cycles CPU). |
| `auto` | The GPU if this machine has one, otherwise the CPU, without complaining. |
| `gpu` | OptiX if the build has it, then CUDA. If neither works: a warning, and the CPU (default of Cycles GPU). |
| `optix`, `cuda` | That back end. If it does not work, or the build has no OptiX: a warning, and the CPU. |

| Setting | Meaning |
|---|---|
| `cycles:gpus` | `all` (default, as Karma XPU), `first`, or indices such as `0,1` in CUDA's order, fastest first. With `all` a GPU with less than 512 MB free is left out with a warning, unless it is the only one; naming it by index insists. |
| `cycles:gpu_memory_limit` | Megabytes of each GPU Cycles may fill; 0 = all of it. Beyond it textures and scene data go to host memory, which is slower. |
| `cycles:texture_limit` | Largest texture side (0 = none), the other way to fit a scene in the GPU. |

These are read when the render session is created. In Solaris, `UsdRenderers.json` lists them in `restartrendersettings`, so changing one restarts the renderer (not checked in the GUI).

In the environment, `CYCLES_DEVICE` and `CYCLES_GPUS` beat the scene: put them in `houdini.env` to make the Solaris viewport and every `husk` use the GPU, or set them for one render:

```bash
CYCLES_DEVICE=optix husk --renderer HdHouCyclesPlugin -o out.exr scene.usd
```

The EXR header says what was used: `device` (for several GPUs `Multi Device: [name] [name]`) and, on one device, `peakMemory` in bytes. A multi device does not add up its GPUs' memory, so it does not report it.

### CUDA or OptiX

Both give the same image within 1 % (`M08_gpu_parity`). OptiX uses the ray tracing hardware of RTX cards. Its kernels are compiled by the driver the first time, a few seconds, then cached in `~/.cache/NVIDIA/OptixCache`. CUDA kernels are ready to load. Which is faster depends on the scene; the numbers measured here are in [What was measured](#what-was-measured).

### When it goes wrong

- **No GPU, no driver, kernels not installed, or a bad `cycles:gpus` index:** warning on stderr and render on the CPU (`M08_device_cpu_gpu`, `M08_gpu_multi`).
- **The GPU cannot be opened** (no context, driver mismatch): same, the session is created again on the CPU.
- **The GPU fails once rendering** (out of memory, kernels that do not load): the message `hdHouCycles: error: rendering on '<device>' failed: <reason>` on stderr, and what happens next depends on who is rendering. **In husk** the same command line runs again on the CPU, with a warning, from its first frame; `CYCLES_DEVICE_FALLBACK=off` ends husk with exit code 1 instead, as does any error on the CPU itself. **In Solaris** the image stays as it is, black if nothing was rendered: the Cycles scene is on that device and every Hydra prim points into it, so there is no retry (`M08_gpu_errors`, husk only).
- **Another program is using the GPU:** the path states stay within a third of its free memory, so the render is slower instead of failing, and the kernels and scene spill to host memory as far as Cycles can move them. With another program holding 11 GB and 10 GB of two cards, everything here still rendered, including on the GPU with 0.8 GB free. Before the cap, a render on both cards failed with `System is out of GPU memory` on that GPU.

## What differs from the CPU

- **Denoising** stays on the CPU (OIDN): `denoise_device` is not changed, and Houdini's OIDN build was not looked at for GPU support. It works with a GPU render (`M07_denoise` in `M08_gpu_parity`).
- **Volumes** use dense grids, because Cycles is built without NanoVDB on CPU and GPU alike. Same image, more memory than NanoVDB would take. See `M05_vdb_density` in `M08_gpu_parity`.
- Scene building (BVH for CUDA, subdivision, image loading) runs on the CPU in both cases.

Everything added to Cycles itself by `patches/cycles/` works on the GPU as well: rolling shutter, `shadow:distance`, the `unoccluded;` passes, the data passes of a Matte. The kernels have to be rebuilt whenever a patch touches `src/kernel`.

## Building

The earlier failures (M0, M8) came from CUDA 13.1, whose `crt/math_functions.h` clashes with glibc 2.42 and later over `rsqrt`/`rsqrtf`. **CUDA 13.5 has the fix** (`_NV_RSQRT_SPECIFIER`), so nothing needs patching and no container is needed.

| Piece | Version | Where it comes from |
|---|---|---|
| CUDA toolkit | 13.5 | `/usr/local/cuda-13.5`; nvcc is not in `PATH`, the script finds it through `CUDA_TOOLKIT` |
| Host compiler for nvcc | g++ 15.3.1 | `/usr/bin/g++-15`, passed with `-ccbin`. nvcc also accepted g++ 16 on a small file; the kernels were not tried with it |
| OptiX headers, only with `CYCLES_OPTIX=on` | 8.0.0 (ABI 87) | `tools/fetch_optix_headers.sh`, a clone of `NVIDIA/optix-dev` into `third_party/` (git-ignored). Only needed to build: the runtime is `libnvoptix.so.1` of the driver |
| Architectures | `sm_75` (RTX 20), `sm_86` (RTX 30), `sm_89` (RTX 40), `sm_120` (RTX 50), `compute_75` (PTX the driver can compile for cards newer than these) | `CYCLES_CUDA_ARCHS` |

OptiX kernels are PTX for `sm_75`, not Cycles' `sm_50`: CUDA 13 dropped older targets (`tools/patch_cycles.sh`). So cards older than compute capability 7.5 are not supported (GTX 16 and RTX 20 are the oldest that work).

```bash
tools/build_gpu_kernels.sh /opt/hfs21.0
```

```bash
tools/build.sh /opt/hfs21.0
```

```bash
tools/build.sh /opt/hfs22.0
```

- `build_gpu_kernels.sh` compiles into `build/cycles-kernels/src/kernel/` and writes `BUILD_INFO.txt`. 1 to 4 minutes per architecture on 12 cores, 150 MB of disk. The kernels depend only on Cycles' sources, so both Houdinis share them. Rebuild them when `src/kernel` or `src/util` of Cycles change, or when a patch in `patches/cycles/` touches them.
- `configure_cycles.sh` turns on the CUDA device code unless `CYCLES_GPU=off`. It needs no toolkit: CUDA is loaded with `cuew`. `CYCLES_OPTIX=on`, for it and for `build_gpu_kernels.sh`, adds OptiX: it fetches the headers and builds the OptiX kernels too.
- `cmake --install` copies the kernels to `<plugin>/cycles/lib/`. Without kernels the plugin is CPU only and says so when a GPU is asked for.

An RPM made with `tools/make_rpm.sh` carries the CUDA kernels in `/opt/hou_cycles_delegate/<N>/houdini/dso/usd_plugins/hdHouCycles/cycles/lib/` with `BUILD_INFO.txt`, about 20 MB of the package. At run time they need an NVIDIA driver and nothing else. `tools/make_rpm.sh` refuses a build with OptiX unless `RPM_OPTIX=on`.

### Licence of the OptiX headers

The headers are under NVIDIA's *Software Developer Kits, Samples and Tools License Agreement*, not an open source licence. They are not in this repository. Their function table and stubs are compiled into `hdHouCycles.so`. Whoever publishes a package should read that licence, in particular §1.1(ii) on binary distribution and §1.5, which asks for a notification to NVIDIA before use in a commercial application. See [licensing.md](licensing.md). That is why OptiX is opt-in and the packages leave it out for now.

## Tests

The `M08_gpu_*` scenes end successfully with `SKIPPED: no GPU` on a machine without one. `CYCLES_TEST_GPU=0` skips them on any machine, `CYCLES_TEST_GPU=1` makes a missing GPU a failure.

| Scene | Checks |
|---|---|
| `M08_device_cpu_gpu` | The scene's `optix` request is honoured or, with no GPU (also forced with `CUDA_VISIBLE_DEVICES=""`) or no OptiX in the build, warns; `gpu` takes what there is; `auto` is silent; a bad name warns; `CYCLES_DEVICE` beats the scene |
| `M08_gpu_parity` | 20 scenes (textures, IES, curves, points, subdivision, instancing, MaterialX, SSS, displacement, VDB, fog, depth of field, motion blur, AOVs, denoise, shadow catcher) on CPU, CUDA and, in a build with it, OptiX: largest difference of 8x8 pixel blocks under 10 % of the brightest block. Measured: at most 0.08 % |
| `M08_gpu_multi` | `cycles:gpus` `first`, `all`, a list, one index and a bad index, on CUDA and OptiX; the EXR header names the GPUs |
| `M08_gpu_memory` | `cycles:gpu_memory_limit` of 1 MB gives the same image |
| `M08_renderer_variants` | Both renderers load, Cycles CPU stays on the CPU and Cycles GPU goes to the GPU or warns and uses the CPU; authored names, the environment and a setting that arrives later beat the default. Not skipped without a GPU |
| `M08_gpu_errors` | A kernel load failure (Cycles' own `CYCLES_CUDA_ADAPTIVE_COMPILE`, which wants sources the install does not have): husk says so and renders the right image on the CPU; with `CYCLES_DEVICE_FALLBACK=off` it exits non-zero |

To run a whole suite on a device: `CYCLES_DEVICE=cuda tests/run_all.sh /opt/hfs21.0`. Scenes whose check expects the CPU fail there by design; the result of this run is in [What was measured](#what-was-measured).

## What was measured

On a desktop with two NVIDIA cards; Houdini 21, wall clock of husk including about 1.5 s of startup):

| 1024 x 1024, 256 samples, no adaptive sampling | CPU | CUDA, card A | OptiX, card A | CUDA, both | OptiX, both |
|---|---|---|---|---|---|
| `M05_vdb_density` | 184.8 s | 9.2 s | 9.2 s | 7.5 s | 7.7 s |
| `M04_sss` | 28.7 s | 3.4 s | 3.3 s | 3.5 s | 3.6 s |
| `M02_curves` | 10.7 s | 3.0 s | 3.2 s | 3.3 s | 4.8 s |

These scenes are small, so startup dominates and OptiX shows no advantage over CUDA; a scene with much more geometry would show more. Only the volume is heavy enough for a second GPU to help.

The first OptiX render compiles the kernels (about 3 s more on one GPU, cached afterwards).

**The whole suite on OptiX** (a build with `CYCLES_OPTIX=on`, `CYCLES_DEVICE=optix CYCLES_GPUS=first tests/run_all.sh /opt/hfs21.0`, including the live-edit scenarios, which is the Hydra path of the viewport), with the patches up to 0008 in: 252 of 255 pass with the CPU's reference values.

| Scene | Why it failed |
|---|---|
| `M08_device_cpu_gpu`, `M08_gpu_multi` | By design: the environment overrides the device they test. They pass without it. |
| `M07_motion_blur_vectors` | Its Karma values were not recorded yet at that point. It passes on CUDA and OptiX since. |

The same seed is not bit-identical on a GPU: in `M08_samples_noise` 120 of 1024 pixels differ, by at most 1e-6, because a pixel's samples are added in the order its paths finish. That check allows it on a GPU. In an earlier run of this suite `M05_volume_properties` failed once and passed when run again alone; it passed in this one.

## Still missing

GPU:
- A CPU retry in Solaris after rendering has started (husk has one).
- The peak memory of a multi device.
- The Solaris GUI: `restartrendersettings`, the viewport on a GPU and the Cycles CPU and Cycles GPU entries of its menu were not opened there. `tests/run_live.sh` with `CYCLES_DEVICE` covers the Hydra side.
- AMD and Intel GPUs. CUDA kernels for cards older than RTX 20 / GTX 16.
- OIDN on the GPU and the OptiX denoiser.
- The suite on a GPU was last run whole on patches up to 0008; 0009, 0010, 0011 and 0014 were checked on their own scenes: see the table below.

Core patches, what each has been through. "Suites" is the whole CPU suite on Houdini 21 and 22 at e3f2320, 276 of 276 on both:

| Patch | What it is for | Scene | CPU | GPU |
|---|---|---|---|---|
| 0001 `gpu-memory-limit` | `cycles:gpu_memory_limit` | `M08_gpu_memory` | suites | whole suite |
| 0002 `gpu-busy-memory` | A GPU other programs are using renders slower rather than failing | none: no check asserts it, it was seen while measuring (above) | suites | whole suite |
| 0003 `rolling-shutter-direction` | Karma's rolling shutter | `M06_rolling_shutter`, `M06_rolling_shutter_karma` | suites | whole suite |
| 0004 `light-shadow-distance` | `shadow:distance` | `M03_shadow_distance` | suites | whole suite |
| 0005 `blocked-light-passes` | `unoccluded;` and `shadow;` | `M07_unoccluded` | suites | whole suite |
| 0006 `holdout-data-passes` | A Matte keeps depth, normals and ids | `M09_holdout_matte` | suites | whole suite |
| 0007 `motion-pass-with-blur` | Motion vectors with blur on | `M07_motion_blur_vectors` | suites | whole suite |
| 0008 `portals-block-the-background` | Portals as Karma measures them | `M03_portal_block` | suites | whole suite |
| 0009 `lightgroups-on-closure-passes` | `C<RD><L.'tag'>` and the like | `M07_lightgroup_closures` | suites | its scene |
| 0010 `object-bounce-limits` | Per-object `diffuselimit`, `reflectlimit`, `refractlimit` | `M08_object_limits` | suites | its scene, CUDA only |
| 0011 `holdout-passes` | `holdout;<expr>` and `holdouts;<expr>` | `M09_holdout_passes` | suites of 1.12.0 (f59f826) | its scene, CUDA and OptiX, Houdini 21 |
| 0014 `volume-aovs` | AOV Output nodes in volume shaders (the pyro shader's AOVs), opacity-composited | `M05_pyro_aovs` | suites of 1.15.0 on Houdini 21 and 22 | its scene and `M05_extinction_modifier`, `M05_pyro_fireintmode`, `M05_pyro`: CUDA and OptiX, Houdini 21, same values as the CPU |
| 0016 `hair-motion-bounds-radius` | Moving curves on CUDA: the hair bounds include the radius of every motion step (they held only the centreline's sweep, so CUDA's top-level BVH cut the blur; Embree and OptiX were right). Host code: the kernels are unchanged | `M09_curve_motionblur`, `M06_motionblur_curve_tubes` (CPU, CUDA and OptiX compared in the check) | suites on Houdini 21 and 22 (292 of 292 each, 43f5c98) | its scenes and every curve and ribbon blur scene, CUDA and OptiX, Houdini 21 and 22 (in those suites) |
| 0017 `aov-compositing` | AOVs composited by opacity along the camera ray, as Karma: surfaces write with their opacity through transparent ones, overlapping volumes share each step's opacity by extinction, AOV Output nodes in OSL (renderer outputs read after the group ran; CPU, as OSL); the film marks AOV passes unused when there are none (0014's march for AOVs ran in every scene with a volume) | `M07_karma_aov_surface`, `M07_karma_aov_surface_osl`, `M05_volume_aov_overlap`, `M05_pyro_aovs` | suites on Houdini 21 (314 of 314) and 22 (313 of 314: `M03_sky_atmosphere` failed once and passed three reruns), on the branch before the merge; on main 2026-11-10: 21 319 of 319, 22 318 of 319 (`M00_loads` crashed at start and passed on rerun) | its scenes and the volume / AOV scenes it touches, CUDA and OptiX, Houdini 21, the M08 GPU scenes on 21 and 22 |
| 0018 `volume-light-sampling` | Volumes lit as Karma lights them: emissive geometry that is not a light (`Shader::emission_is_light` off) only through scattered rays that may still scatter; volumes with `kma_volume`'s modifiers (`Shader::volume_nee_only`) by light samples only (constant background light kept on when such a volume exists); a scattered ray keeps the phase mixture's pdf for MIS | `M05_modifiers_dome`, `M05_volume_emissive_geometry`, `M05_modifier_levels` | suites on Houdini 21 (314 of 314) and 22 (313 of 314: `M03_sky_atmosphere` failed once and passed three reruns), on the branch before the merge; on main 2026-11-10: 21 319 of 319, 22 318 of 319 (`M00_loads` crashed at start and passed on rerun) | its scenes and the volume / AOV scenes it touches, CUDA and OptiX, Houdini 21, the M08 GPU scenes on 21 and 22 |
| 0019 `volume-density-scale` | `Volume::density_scale`: the density per scene unit without object space (which also divided it by the object's scale). Host code: the kernels are unchanged | `M05_default_volume` (squashed slabs, 1 - exp(-d)), `M05_vdb_velocity`, `M09_visibility_prim_types` (scenes in centimetres) | suites on Houdini 21 (314 of 314) and 22 (313 of 314: `M03_sky_atmosphere` failed once and passed three reruns), on the branch before the merge; on main 2026-11-10: 21 319 of 319, 22 318 of 319 (`M00_loads` crashed at start and passed on rerun) | host code; its scenes on CUDA and OptiX, Houdini 21 |
| 0020 `phong-bsdf` | A Phong BSDF (`CLOSURE_BSDF_PHONG_ID`: eval, sampling and pdf in the kernel, SVM node `phong_bsdf`, OSL closure `phong`), what Karma's default surface gloss is | `M04_native_phong` (18 analytic cases: CPU, OSL, CUDA and OptiX in one check), `M03_default_surface_phong` | suites on Houdini 21 (321 of 321, GPU scenes included) and 22 (320 of 321 in the run; `M00_loads` hit the licence segfault and passed alone) | `M04_native_phong` on CUDA and OptiX, Houdini 21; the default surface's gloss probe (Karma 22 against CPU, CUDA and OptiX): the same values to 4 decimals. The kernels were rebuilt for it: about 28 minutes on this machine (`CYCLES_OPTIX=on JOBS=2`, the four cubins and the OptiX modules, with other builds running) |
| 0021 `light-motion` | Lights that move over the shutter: a Cycles light gets motion steps (extra `KernelLight` entries after the portals), read at the ray's time by light sampling, visible lights, MIS, volumes, MNEE and the light tree (whose `light_tree_sample` and `light_tree_pdf` take the time). Kernel change | `M06_motionblur_lights`, `M06_motionblur_light_distant` | suites on Houdini 21 and 22 (this branch) | both scenes in `M08_gpu_parity`: CUDA and OptiX equal to the CPU (difference 0.000), Houdini 22 |
| 0024 `mx-cell-noise` | White Noise dimensions `MX2D` / `MX3D`: MaterialX's cell noise (the Jenkins hash of the integer cell, as `hash_uint2/3/4`), value and `mx_vcellnoise` colour, in SVM and OSL. Kernel change | `M04_mtlx_cellnoise` (7 cells against a Python port), `M04_karma_hextiling*` | Houdini 21 (CPU; full suite in the changelog) | `M04_mtlx_cellnoise` and `M04_karma_hextiling_normal` on CUDA, Houdini 21: pass. The OptiX kernels (with OSL) compile; they were not run: the core of that branch is built without OptiX (`CYCLES_OPTIX=on` for the core was not used), the run fell back to the CPU with the usual warning. The kernels took about 40 minutes (`CYCLES_OPTIX=on JOBS=2`) |
| 0025 `karma-physical-lens` | Karma's physical lens in the camera kernel: `PANORAMA_FISHEYE_ORTHOGRAPHIC` (`polar_orthographic`), a turn of the aperture after the anamorphic squeeze, an aperture image sampled from a table of CDFs (`bokeh_map`), OpenCV distortion of the lens coordinates, lens curvature and a tilted plane of focus. Kernel change | `M06_lens_distortion`, `M06_lens_tilt`, `M06_bokeh_lens` (against Karma 22) | suites on Houdini 21 (354 of 354, GPU scenes included) and 22 (353 of 354: `M08_device_cpu_gpu` failed because the kernels were not installed yet, passed after) | its three scenes, `M06_motionblur_subd_adaptive`, `M06_rolling_shutter_karma`, `M06_dof` and `M08_gpu_parity` on CUDA and OptiX, Houdini 22: pass. The kernels took about 40 minutes (`CYCLES_OPTIX=on JOBS=2`, with a suite running) |
| 0026 `subdivision-motion` | Catmull-Clark surfaces whose control points move are diced at every motion step (`Mesh::tessellate` evaluates each step's patches at the diced vertices); the kernel object's vertex count and primitive type are written again after dicing. Host code: the kernels are unchanged | `M06_motionblur_subd_adaptive` | the same suites | `M06_motionblur_subd_adaptive` on CUDA and OptiX, Houdini 22: the same image as on the CPU |
| 0030 `object-face-culling` | `Object::face_culling`: Karma's Backface Culling, every ray type (shadow rays included) passes through the culled side; Embree filters, Cycles' BVH, OptiX any-hit. Kernel change | `M09_cull_backface` | M9 gap-closing suites on Houdini 21 and 22 (358 of 358 each) | its scene on CUDA and OptiX, Houdini 21 and 22; `M08_gpu_parity` (difference 0.000) |
| 0031 `volume-stack-hidden-from-camera` | A volume around the camera stays in the volume stack when camera rays do not see it, and is skipped per ray type (a surface inside a `-primary` fog is shadowed through it). Kernel change | `M09_camera_in_hidden_volume` | M9 gap-closing suites | its scene on CUDA and OptiX, Houdini 21 and 22 |
| 0032 `object-not-light-source` | `Object::is_light_source`: Karma's Treat As Light Source 0, out of light sampling and its emission one bounce more. Kernel change | `M09_treat_as_lightsource` | M9 gap-closing suites | its scene on CUDA and OptiX, Houdini 21 and 22; `M08_gpu_parity` (difference 0.000) |
| 0033 `karma-lens-tint-aberration-maps` | The rest of Karma's physical lens: a weight per camera ray (tint, intensity, exposure, `tint_map`, vignetting on every projection, panoramas included) that alpha does not see (`path.lens_alpha_scale`), chromatic aberration (a wavelength per camera ray, `PRNG_LENS_WAVELENGTH`, its colour and refraction through the image plane), lens maps (focus, aperture from an f-stop, curvature, anisotropy, time offset and scale) read at each camera ray, `tscale` without a rolling shutter. Kernel change | `M06_lens_tint`, `M06_lens_vignetting`, `M06_lens_aberration`, `M06_lens_maps`, `M06_lens_distortion`, `M06_rolling_shutter_karma` | M6 gap-closing suites on Houdini 21 and 22 (369 of 369 checks each) | Its scenes, `M06_motionblur_volume` and `M08_gpu_parity` on CUDA and OptiX (`CYCLES_DEVICE_FALLBACK=off`), Houdini 21: pass. Kernels rebuilt in about 23 minutes (`CYCLES_OPTIX=on JOBS=4`) |
| 0034 `attribute-motion-steps` | `Attribute::motion_steps`: copies of an attribute at uniform times over the shutter, carried by the attribute map and `AttributeDescriptor` (count and stride) and interpolated at the ray's time by `primitive_surface_attribute_*` for every surface primitive; the n-gon centres of every copy of a subdivision attribute. Kernel change | `M06_motionblur_primvar_moving`, `M06_motionblur_primvar_curves`, `M06_motionblur_primvar_subd`, `M06_motionblur_primvar` | the same suites | Its scenes on CUDA and OptiX (`CYCLES_DEVICE_FALLBACK=off`), Houdini 21: pass |
| 0040 `background-holdout-indirect` | `Object::is_background_holdout` (Karma's Background holdout): indirect rays see its plate (diffuse albedo) plus the lights with `Light::is_shadow_catcher` off, and the path ends; such lights (and a background with the flag, carried on the world shader) are left out of the shaded catcher path at the catcher and on the ray leaving it: Karma's Illuminate Background Holdout. Host and kernel change | `M09_illuminate_holdouts` | M9 gap-closing-2 suites on Houdini 21 and 22 (365 of 365 each: 316 scenes, 49 live scenarios) | its scene, `M09_shadow_catcher`, `M09_holdout_passes`, `M09_fur_medulla` and `M08_gpu_parity` on CUDA and OptiX, Houdini 21 and 22 (kernels for `sm_75` and `sm_120` built in the branch) |
| 0041 `object-caustics` | `Object::caustics`: Karma's Enable Caustics per object, the caustics the object casts (0 the integrator's switches, 1 on, 2 off), read where its closures are set up, SVM and OSL. Kernel change | `M09_caustics_per_object` | M9 gap-closing-3 suites on Houdini 21 and 22 (367 of 367 each: 318 scenes, 49 live scenarios) | its scene, `M08_light_paths` and `M08_gpu_parity` on CUDA and OptiX, Houdini 21 and 22 |
| 0050 `parallel-dicing` | Adaptive subdivision diced on all threads: meshes below 10 000 faces side by side, every mesh's faces split in blocks of 256 in parallel and its subpatches diced in parallel, numbered and ordered as the serial code numbers them (an edge vertex shared by subpatches is written by the last of them, as before), so the diced mesh is the same vertex for vertex; stitching keys numbered by a sort instead of a hash map, the stitching maps reserved; the constant part of `Camera::world_to_raster_size` is computed in `Camera::update`; `Scene::dicing_threads` for the render statistics. Host code: the kernels are unchanged | `M04_dicing_parallel` (and the subdivision, displacement and dicing scenes: same images) | its scene and the 17 `M02_subdiv*`, `M04_displacement*`, `M04_dicing_*`, `M06_motionblur_subd*` scenes pass on Houdini 21 and 22; on 22 their images and those of four production scenes are identical to release 1.21.0's | host code; not run on a GPU |
| 0051 `subd-memory` | Less memory for diced meshes: `DiagSplit::post_split` builds the stitching maps only for a mesh with true displacement, `GeometryManager::displace` frees them once it has stitched positions and normals and walks the keys in the multimap instead of a hash set of them (the same sums in the same order), and the allocator's free memory is given back to the system after dicing and after displacement (tcmalloc's `MallocExtension_ReleaseFreeMemory` when the process uses it, else `malloc_trim`); `Scene::stitching_map_entries` for the render statistics. Host code: the kernels are unchanged | `M04_dicing_stitching_maps` (and the subdivision, displacement and dicing scenes: same images) | its scene, the 17 `M02_subdiv*`, `M04_displacement*`, `M04_dicing_*`, `M06_motionblur_subd*` scenes and the live `displacement_edit` and `subdivision_switch` pass on Houdini 21 and 22; on 22 a production set, a displaced creature and a Houdini sample scene render identical images with and without the change | host code; not run on a GPU |
| 0052 `light-bvh` | Rays that may hit a light (MIS, camera-visible lights, shadow linking) find it through a balanced hierarchy of the point, spot and area lights' boxes (over their motion steps), built by `LightManager::device_update_lights` once there are 16 or more; distant lights are still tested one by one. The per-light test is Cycles' loop body unchanged (`lights_intersect_lamp`); new kernel arrays `light_bvh_nodes`, `light_bvh_prims` and three integrator ints in place of its padding. Kernel change | `M03_many_lights_mis` | see third_pass.md | CUDA and OptiX kernels rebuilt (CUDA 13.5, sm_75 to sm_120 and OptiX PTX): `M03_many_lights_mis`, `M08_gpu_parity`, `M08_gpu_multi`, `M08_gpu_memory`, `M08_gpu_errors` and `M08_device_cpu_gpu` pass on Houdini 21 and 22 with OptiX and CUDA on both cards (RTX 5060 Ti, RTX 2080 Ti): the same 255 hierarchy nodes and the CPU's image within 1 % |
| 0053 `coincident-surfaces` | Rays that leave a triangle (bounce, light and AO rays) always start off its plane, on the side they leave to, by Cycles' own `ray_offset` (256 float steps of the position); the triangle is still skipped. Cycles offset only when a test showed the ray would miss its own triangle, so a primitive lying in the same plane (duplicated geometry) was hit at t = 0 and shadowed the surface. Kernel change | `M09_coincident_surfaces` | see occlusion_dome.md | CUDA and OptiX kernels rebuilt: `M09_coincident_surfaces`, `M03_many_lights_mis` and the `M08_gpu_*` scenes pass on Houdini 21 and 22 with CUDA and OptiX on both cards |

Core (`patches/cycles/`, 0001 to 0011, 0014, 0016 to 0021, 0024 to 0026 and 0030 to 0034, 0040, 0041, 0042, 0050, 0051, 0052 and 0053 are written):
- OSL on the GPU: this OSL is built without OptiX, so `cycles:shading_system osl` renders on the CPU, with a warning, see [osl.md](osl.md).
- `holdout;` and `holdouts;` with a light group: `PASS_HOLDOUT*` have no light groups.
- `unoccluded;` with a light group: `PASS_BLOCKED*` have no light groups. Light partly lost through a transparent surface is not counted.
- Per-object limits have no volume limit: `karma:object:volumelimit` is global.
- With refractive caustics on, Karma's caustic is brighter than Cycles' (2.6 against 1.8 in `M08_light_paths`), not explained. With a shutter not centred on the frame, Karma's motion vectors are about 8 % shorter, not explained.
- Without caustics, light through glass ignores Fresnel: about 10 % brighter than Karma under three panes.
- The pixel filter against Karma's (its alpha is hard-edged), the blocker's `space`, gobo `blur`.
