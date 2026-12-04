# User guide

For artists who want to render a Solaris / USD scene with Cycles instead of Karma. For building from source, see
[building.md](building.md); for exactly what is and is not supported, karma_parity.md.

**What you get:** Cycles 4.4.0 as a Hydra renderer in Houdini 21.0 or 22.0 on Linux, on the CPU or NVIDIA GPUs ([gpu.md](gpu.md)). It is
still early software. Geometry, UsdLux lights and Karma's light filters, UsdPreviewSurface /
MaterialX / Karma materials, volumes, depth of field, motion blur, panoramic cameras, AOVs and LPEs, denoising, shadow
catchers, hair and instancing work. The licence is Apache-2.0, see [licensing.md](licensing.md).

## Install

### From the source code

The delegate is distributed as source code. [building.md](building.md) lists the requirements and the steps, including
the GPU kernels. `tools/build.sh /opt/hfs21.0` installs into `install/hfs21`; point Houdini at it with:

```bash
export HOUDINI_PACKAGE_DIR=$PWD/install/hfs21/houdini/packages       # or .../hfs22/...
```

The build must match your Houdini's major version, because the libraries are Houdini's. Upgrading is updating the
sources and building again.

### Check that it works

Start Houdini and open a Solaris (LOP) viewport. The renderer menu above the viewport, where it says Houdini GL or
Karma, should list **Cycles CPU** and **Cycles GPU**. In a shell, `echo $HOU_CYCLES_DELEGATE_VERSION` inside Houdini's environment shows
the installed version. Without a GUI:

```bash
cd /opt/hfs21.0 && source houdini_setup && cd -
husk --renderer HdHouCyclesPlugin -o out.exr scene.usda
```

## Rendering with Cycles

There are two entries, as with Karma CPU and Karma XPU. **Cycles CPU** renders on the CPU. **Cycles GPU** renders on the
NVIDIA GPUs with 512 samples, and on the CPU with a warning when there is no usable GPU ([gpu.md](gpu.md#cycles-cpu-and-cycles-gpu)).
They are the same renderer and give the same image: anything you set yourself wins over the entry's default, including
`cycles:device`.

- **Viewport:** choose either in the renderer menu of the Solaris viewport. The image refines progressively and
  restarts when you move the camera or edit the scene. The viewport copies pixels through the CPU (no OpenGL
  interop), which is fine for moderate resolutions.
- **Final frames:** in a **USD Render ROP**, set *Renderer* to **Cycles CPU** or **Cycles GPU**. (`husk` from the command line:
  `--renderer HdHouCyclesPlugin` or `--renderer HdHouCyclesGPUPlugin`.)
- Add at least one light. If a stage has none, `husk` adds its own very bright headlight. A dome light gives
  soft ambient light but, as in Karma, is not visible to the camera: the background is transparent.

## Settings

Create a **Render Settings LOP**. It has a **Cycles** tab (create the node after installing; for an older node use
*Initialize Parameters > Rebuild Renderer-Specific Parameters*). As with Karma's tab, a value is only written when
its control menu on the left is set to *Set or Create*.

| Setting | Meaning |
|---|---|
| Pixel Samples (`cycles:samples`) | Samples per pixel. Cycles may stop earlier when adaptive sampling decides the image has converged. |
| Threads | CPU threads, 0 for all. Takes effect on the next render, not on a running one. |
| Panorama Lens and its fisheye / latitude / longitude settings | Turn the render camera into an equirectangular, fisheye, mirror ball or cylindrical camera. |
| Aperture Blades, Rotation, Ratio | Bokeh shape (only meaningful with depth of field). |
| Device (`cycles:device`), GPUs, GPU memory limit | `cpu` (default), `auto`, `gpu`, `cuda`, `optix` on NVIDIA GPUs; a device that cannot be opened falls back to the CPU with a warning. See [gpu.md](gpu.md). |

The tab has many more (noise threshold, time limit, bounces, clamp, caustics, pixel filter, denoising, motion blur
and shutter, volume and light-path options): [settings_reference.md](settings_reference.md) lists every control with its default and help,
[render_settings.md](render_settings.md) what the names do and [render_settings_ui.md](render_settings_ui.md) how they are wired. Lights, geometry and render vars have their own Cycles folders on the
Light, Render Geometry Settings and Render Var LOPs.

The standard tab of the Render Settings LOP also applies: resolution and crop (data window, including
overscan), the render camera, included purposes, **Disable Motion Blur**, **Disable Depth of Field**,
**Instantaneous Shutter** and the shutter range. Motion blur needs time samples on the stage: keyframes on a Transform LOP write only one, at the current frame, so
nothing blurs (in Karma either) until a **Motion Blur LOP** or Cache LOP adds samples around the frame. The full list of names is in
[render_settings_ui.md](render_settings_ui.md).

## What is supported

| Area | Supported | Not yet |
|---|---|---|
| Geometry | Meshes, subdivision (Catmull-Clark with creases and holes, Loop), implicit shapes, curves as round tubes, flat and oriented ribbons, points as spheres and discs, NURBS patches (with trim curves) and curves, point instancers (also nested) and Houdini's Packed Primitives with per-instance colour, attributes and object properties, hair and curve settings, geom subsets, purposes | Periodic NURBS domains, generic primvars on ribbons and discs, Cryptomatte names per instance |
| Lights | Dome (HDRI, rotation, portals), distant, sphere, cylinder, rect, disk, geometry lights, volume lights, Karma's physical sky and Sky Atmosphere, cone shaping, focus, IES, colour temperature, exposure, `treatAsPoint` / `treatAsLine`, `shadow:enable` / `color` / `distance`, light and shadow linking, Karma's light filters (gel, barn door, gobo, blocker, attenuation) | Geometry lights that keep the material assigned to the mesh. Sky Atmosphere: alpha is 1 where Karma writes the atmosphere's opacity, and it does not fog scene objects. A vertical wall under the physical sky gets about 30 % more light |
| Materials | UsdPreviewSurface, UsdUVTexture, MaterialX `standard_surface` and OpenPBR, 814 of the 898 MaterialX `ND_*` definitions, 20 of Karma's 55 `kma_*` nodes, UDIM, normal maps, bump and true displacement, Cycles' own shader nodes ([below](#cycles-shader-nodes-native)) | VEX, OSL on the GPU (OSL works on the CPU with `cycles:shading_system osl`, see [osl.md](osl.md)), the remaining `ND_*` and `kma_*` nodes ([mtlx_coverage.md](mtlx_coverage.md)). Unknown nodes are replaced by defaults with a warning in the log |
| Volumes | OpenVDB volumes and level sets, Houdini field assets, `kma_volume`, Karma's pyro shader, MaterialX volume closures, fog boxes, per-object volume properties, `extinctionmodifier` and the pyro Extinction Falloff, pyro AOVs | Karma's own noise on volumes is large, so volume scenes are compared by ratios; an unsaved SOP volume cannot be opened in `husk` |
| Camera | Perspective, orthographic, depth of field, camera / object / deformation / velocity motion blur (subdivision surfaces and points too), shutter curve, rolling shutter (also from `kma_physicallens`), bokeh blades, aspect ratio conform policy, fisheye, equirectangular, crop, overscan, multiple cameras | Primvars that change over the shutter follow the ray's time; Karma's physical lens is read whole (tint, vignetting, chromatic aberration, lens maps); a volume's velocity blur is Karma's for a uniform velocity, approximate otherwise |
| Output | `color`, depth, position, normal, UV, `primId`, motion vectors, AO, albedo, sample count, primvar AOVs, light path expressions, light groups, Cryptomatte, OpenImageDenoise, multichannel EXR ([aovs.md](aovs.md)) | `element`, `instanceId`, `Ng`, `P_camera`, facing ratio, `velocity`, statistics AOVs, deep images, checkpoints |
| Sampling and devices | Pixel samples, adaptive sampling, noise threshold, time limit, seed, bounces, clamp, caustics, pixel filter ([render_settings.md](render_settings.md)); CPU and NVIDIA GPUs (CUDA; OptiX in a custom build) | AMD and Intel GPUs, colour management (husk does it) |

Cycles' Principled BSDF is not Karma's material model, so `standard_surface` and OpenPBR materials look close but
not identical (within about 12 % on the test scenes; metals, sheen and clear coat differ most). Lights were calibrated against
Karma.

## Cycles shader nodes (native)

Besides translating Karma, MaterialX and UsdPreviewSurface materials, the delegate has Cycles' own shader nodes (Principled
BSDF, Glass, Noise Texture, Color Ramp, Mix Shader, ... 89 of them, list in [cycles_native_nodes.md](cycles_native_nodes.md); one help page per node, with a
shaderball picture of every material, in [help/](help/README.md); the Phong BSDF node, added after the pages were made, has none yet)
available as Houdini shader nodes, like Karma's `kma_*`:

1. In a Material Library LOP, add the tool **Cycles Material Builder** (Tab menu of the network, submenu *Cycles*, or the shelf
   tool of the same name). It creates a builder subnet with a Principled BSDF wired to the Surface output and empty
   Displacement and Volume outputs.
2. Inside the builder the Tab menu offers the nodes under *Cycles / Shader, Texture, Color, Vector, Converter, Input* (the
   Karma and MaterialX nodes are hidden there, as the Cycles ones are in their builders). Parameter names are Cycles' socket names; enum parameters are menus.
3. Assign the material as usual. The material is authored as `outputs:cycles:surface` (`:volume`, `:displacement`); the
   delegate prefers it over `outputs:mtlx:*`, the universal terminal and Karma's. Karma and Storm ignore the Cycles terminal and
   show the UsdPreviewSurface the Material Library writes for Principled BSDF, Diffuse and Emission (the rest renders as the default grey there); add a MaterialX
   terminal to the same material if Karma should render it too.
4. **Mix Shader**, **Add Shader** and **Emission** have a *Signature* menu (Surface / Volume): a volume closure feeds the Volume
   output.
5. **Color Ramp**, **RGB / Vector / Float Curve** use Houdini's ramp parameter (linear and constant exact, smooth bases as Catmull-Rom).
   **Image / Environment Texture**: `Color Space` is `auto`, `raw`, `sRGB` or any OCIO name; image textures take UDIM patterns.

Differences from Blender worth knowing: the defaults are the Cycles core's (Blender's UI sets others: Principled `Specular IOR Level`
0 against 0.5, Noise `Scale` 1 against 5, Checker colours black against grey), the unconnected `Vector` of a texture is the *Generated*
coordinate (0..1 inside the bounding box of the mesh, not for subdivided meshes), and a few nodes only exist for the EEVEE
renderer (Shader to RGB is not exposed). Point Density needs a VDB and a volume shader; its object transform is not read.

## Shadow catcher, holdouts and ray visibility

These live on the **Render Geometry Settings LOP** (Cycles folder, Shading), or you can use Karma's own nodes: they
author the Karma attributes, which the delegate reads.

- **Holdout Mode** (`primvars:cycles:object:holdout_mode`, or Karma's *Holdout Mode*): *Matte* cuts a hole in the
  image (alpha 0, black) where the object is seen by the camera, and the object stays visible to every other ray
  (reflections, bounce light). *Shadow Catcher* does the same and also measures the shadow other objects cast on it.
  The **Karma Shadow Catcher** and **Background Plate** LOPs work as they are (the background plate image itself is
  composited by Karma's IPR filter, so it does not show with Cycles).
- The catcher's shadow goes to an AOV, not to the beauty: add a Render Var with the LPE `holdouts;shadow;CDL` (or
  `shadow;CDL`) and use it to darken your plate. It is the light the catcher loses, as a fraction (0 unshadowed), and
  it includes indirect light, so it is a little stronger than Karma's under an object. To also get the shadow in the
  alpha channel switch on **Shadow Catcher Alpha** (`cycles:shadow_catcher_alpha`) on the Render Settings LOP.
- A **matte keeps depth, normals and ids**, as Karma's does. The holdout's own light is available as `holdout;<expr>`
  and `holdouts;<expr>` (`holdout;C.*[LO]`, `holdouts;CD.+L`), without light groups. *Illuminate Background
  Holdout* on a light (Karma's toggle, or the Cycles tab's) leaves its shadow out of the shadow AOV, and reflections see a
  Background holdout as its diffuse colour (the plate) lit by such lights only, as in Karma.
- **Render Visibility** (`primvars:cycles:object:rendervisibility`, or Karma's) is a string of Karma's tokens:
  `primary`, `shadow`, `diffuse`, `reflect`, `refract`, `volume`, `sss`. Join with `|`, combine with `&`, negate with
  `-`, `*` is everything, empty is invisible. Examples: `-primary` (a phantom: casts shadows and shows in reflections
  but the camera does not see it), `primary` (camera only), `primary|shadow`, `-shadow` (no shadow). It works on
  every kind of geometry, on emissive meshes (a mesh light follows it) and on instances. `sss` is accepted and
  ignored, and `refract` also covers diffuse transmission.

## Hair and curves

- `kma_hair`, `kma_fur`, `kma_fur_2`, `kma_melanin` and MaterialX `ND_chiang_hair_bsdf` become Cycles' Principled Hair
  (Chiang model). The colour is within about 10 % of Karma's. `kma_fur`'s medulla is built from closures fitted to
  Karma (within about 15 % of its mean colour); its wetness, cortex normals and extra R lobe are ignored. Variation between strands does not match Karma's strand by
  strand. On flat ribbons the hair shader gives colour in Cycles where Karma gives grey.
- **Width Scale**, **Curve Basis** and **Curve Samples** are on the Render Geometry Settings LOP (Geometry). Curves and
  points without `widths` are 1 unit wide, as in Karma. Curve Samples is the number of points per cubic segment (0
  chooses: 8 up to about 10 000 curves, 3 above to save memory; 50 000 strands peaked at about 0.9 GB in a test).
- Curves blur with deformation motion (animated grooms) as meshes do, flat and oriented ribbons and NURBS curves included. Karma 22 does not blur `widths`, nor does the delegate.

## Instances and Packed Primitives

Packed Primitives need no setting: **SOP Import** turns them into point instancers, native instances, Xforms or
meshes (its *Packed Primitives* option) and all four give the same image as Karma. Values that differ per
instance **come from the geometry**, so put them on the packed points before the import:

- `Cd` becomes the instance colour: what the default shader shows, what a **Geometry Color** node gives a material, and what a primvar reader finds as `displayColor` (not `Cd`, in Karma either). Geometry Color does not
  reach instanced point clouds (a limit of Cycles).
- Any float or vector attribute (for example `myval`, `tint`) is readable in the material by name, through a
  `UsdPrimvarReader_float` / `_float3` or `ND_geompropvalue`. An attribute the prototype has itself wins over the
  instance's value, as in Karma.
- `rendervisibility`, `holdoutmode` and `lpetag` (or the Cycles names `holdout_mode`, `lightgroup`) per point set
  that instance's rays, holdout mode and light group. In nested instancing the nearest level that has a value wins.
- **Motion blur of instances** uses the transform samples of the instancer. Point velocities (`v`) blur the
  instances only with **Instance Velocity Blur** on, as in Karma (`primvars:karma:object:instance_vblur`, set on the
  Point Instancer; the acceleration variant is untested).
- A `Cd` on Packed Primitives as Xforms is inherited by the geometry below.
- **Hair Procedural**: the colour comes from `Cd` on the guide points (*Guide Attributes to Copy* has it by default; on the guide primitives it is not copied, in Karma too) and shows as above. Generate writes the strands on the guide prim, so bind a material there, not on the procedural prim.
- 100 000 instances render in about 740 MB.

## Known limits

- Linux, Houdini 21 and 22 only. GPUs: NVIDIA only, RTX 20 / GTX 16 or newer ([gpu.md](gpu.md)). A GPU that fails while rendering makes `husk` run the same command again on the CPU (`CYCLES_DEVICE_FALLBACK=off` turns that off); in Solaris only a message is printed.
- The Solaris viewport was checked by hand in the GUI (Houdini 22, 2026-11-08), not by an automated test; a manual procedure is in `tests/manual/README.md`. The
  Hydra side (sync, convergence, restart) is tested headlessly by `tests/run_live.sh`. The Cycles CPU / Cycles GPU menu entries were checked headlessly only.
- The default smoke of a VDB volume without a material is much thinner than Karma's; give it a material.
- A mesh with no `subdivisionScheme` is subdivided (USD's default is Catmull-Clark). Set it to `none` for polygons.

## Volumes in Houdini formats

Cycles reads what Karma reads, through the Volume LOP, SOP Create or SOP Import, or a hand-written `Volume` prim:

| Source | Read |
|---|---|
| `.bgeo`, `.bgeo.sc`, `.bgeo.gz`, `.geo` with Houdini volumes (`density`, `temperature`, `flame`, `vel.x`...) | yes |
| The same files with OpenVDB primitives, scalar or vector (`vel`), sparse or not | yes |
| `.vdb` through `HoudiniFieldAsset` or `OpenVDBAsset` | yes |
| A SOP volume that was never saved (`op:` path, in the session only) | yes; `husk` cannot reach a session, so write the USD first, as for Karma |
| Heightfields (`height`, `mask`) | yes, as a thin volume, but not the same one: Karma shows a wider, sharp slab. Convert to polygons for terrain, in either renderer |
| A file sampled per frame (`$F` in the path) | yes |
| Packed primitives | no, in Karma neither: unpack them in SOPs |

`fieldIndex` is the number of the primitive in the file, and Solaris writes it for you. In a hand-written asset, if that primitive is not called `fieldName`, Cycles goes by the name
(the USD schema's meaning); Karma ignores `fieldName` altogether, so such an asset can show different fields in the two. Tapered and frustum volumes are resampled onto a regular box with the same
voxel count, so very fine detail at the narrow end is softer than in Karma: use uniform voxels where that matters.

## How close is Cycles to Karma?

comparison/gallery.md shows every test scene rendered by Karma and by this delegate side
by side, with the differences that remain explained (also as a full page, comparison/index.html,
to open in a browser). Features that exist only in Cycles are not in it. The status per feature is in
karma_parity.md.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Cycles CPU and Cycles GPU are not in the renderer menu | The package is not loaded. Check that `HOUDINI_PACKAGE_DIR` points to `install/hfsNN/houdini/packages` of a build made for this Houdini version (21 or 22). Start Houdini from a terminal and look for plugin load errors. |
| `husk` says the renderer is unknown | `HOUDINI_PATH` does not include the install (`<prefix>/houdini;&`), or Houdini's environment was not sourced. |
| Plugin fails to load with a missing `libOpenImageDenoise` or similar | Houdini's `dsolib` folder is not on `LD_LIBRARY_PATH`. `source houdini_setup` and add `$HFS/dsolib`. |
| No Cycles tab on the Render Settings LOP | The node was created before the install; rebuild the renderer-specific parameters as described above. |
| A volume is missing, with `Cannot read volume` on the terminal | The file does not exist, or no primitive has that name or number. See [Volumes in Houdini formats](#volumes-in-houdini-formats). |
| Black or transparent image | There is no light, or only a dome (the dome is invisible to the camera). Add a light and check the camera is the render camera. |
| Everything is far too bright or dark | Check the stage's `metersPerUnit`: the delegate scales the scene by it, and light intensities were calibrated against Karma on scenes in metres and centimetres. |
| Material looks plain grey | The node type is not supported (see the terminal for `Unsupported` warnings) or the prim lacks the material binding. |
| Image is noisy | Raise Pixel Samples, or switch on denoising (`cycles:denoise`, [aovs.md](aovs.md)). |
| The ground of a shadow catcher is black with alpha 0 and no shadow | The shadow is in the `holdouts;shadow;CDL` AOV, not in the beauty (see above). |
| An instance does not take its `Cd` or attribute | The attribute must exist on the packed points before the SOP Import; check the *Packed Primitives* mode and that the attribute matches the pattern (`* ^__* ^usd*` by default). A material that has no Geometry Color ignores `Cd`, in Karma too. |
| `hdHouCycles: error:` and a render on the CPU | The GPU failed (out of memory, driver). Lower `cycles:gpu_memory_limit` or the texture size, or set `cycles:device` to `cpu`. See [gpu.md](gpu.md). |
| The viewport does not update after a change | Report it with the steps; the Hydra restart is tested headlessly, the Solaris viewport only by a manual test. |

Please report problems with the Houdini version, the delegate version (`HOU_CYCLES_DELEGATE_VERSION`), the `husk`
log and, if possible, a small USD file that shows the problem.
