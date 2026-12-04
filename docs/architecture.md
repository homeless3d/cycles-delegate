# Architecture

Hou_CyclesDelegate is a Hydra render delegate (`HdRendererPlugin` id `HdHouCyclesPlugin`, menu label
"Cycles") that translates Hydra prims into a Cycles 4.4.0 scene. Cycles is linked statically into the
plugin `hdHouCycles.so` with hidden symbols; USD, TBB, OIIO, OpenVDB, OCIO, Embree 3 and OpenSubdiv
come from the Houdini install the plugin was built against. All code is in `src/delegate/`; all classes
are named `HdHouCycles*`.

## Components

| File | Class | Role |
|---|---|---|
| `plugin.cpp` | `HdHouCyclesPlugin` | Renderer plugin. Initialises Cycles' resource path from the plugin's `resources/cycles`. Registers a scene-index plugin for renderer "Cycles" (see Light linking). |
| `renderDelegate.cpp` | `HdHouCyclesDelegate` | Prim factory, supported-type lists, render settings, default AOV descriptors, `CommitResources`. Creates the session. |
| `renderSettings.cpp` | `HdHouCyclesSettings` | Render settings that map onto Cycles' integrator, film and session, stored by name and applied at every restart. See [render_settings.md](render_settings.md). |
| `session.cpp` | `HdHouCyclesSession` | The `HdRenderParam` handed to every prim. Owns the `ccl::Session` and scene, the default surfaces and world, `metersPerUnit`, the AOV binding list, render tags, the registry of object sets and linked lights, and the "tile written" flag. Also defines `SceneLock`. |
| `aov.cpp` | `resolveAov`, `AovSpec` | Maps a render var (`sourceType`, `sourceName`, `dataType`, Hydra AOV names) to Cycles passes; parses light path expressions. See [aovs.md](aovs.md). |
| `lightgroup.h` | `lightGroupOfLight`, `lightGroupOfPrim` | Reads `inputs:cycles:light:lightgroup` / `primvars:cycles:object:lightgroup` and Karma's `lpetag` aliases. |
| `renderPass.cpp` | `HdHouCyclesRenderPass` | Per-frame `_Execute`: applies camera, framing, AOV bindings and render tags, resets/starts the session, flags buffers converged. |
| `outputDriver.cpp` | `HdHouCyclesOutputDriver` | Cycles `OutputDriver`; copies finished/partial tiles into the bound render buffers. |
| `renderBuffer.cpp` | `HdHouCyclesRenderBuffer` | CPU `HdRenderBuffer` (`std::vector<uint8_t>`); converts Cycles floats to float32/float16/UNorm8/int32. |
| `camera.cpp` | `HdHouCyclesCamera`, `applyCamera()` | Converts Hydra view/projection matrices into the `ccl::Camera`, adds depth of field (from the `HdCamera`), camera motion and panoramic lenses. `HdHouCyclesCamera` is an `HdCamera` that also keeps its transform samples over the shutter. |
| `motion.cpp` | `sampleTransform()`, `samplePoints()` | Samples transforms and `points` (or velocities / accelerations) over the shutter and resamples them to the odd, uniform step counts Cycles wants. |
| `subdRefine.cpp` | `SubdRefiner` | Uniform Catmull-Clark refinement on the CPU of a subdivision surface that deforms: positions and primvars. |
| `objectSet.cpp` | `HdHouCyclesObjectSet` | The `ccl::Object`s that place one `ccl::Geometry` in the scene. Shared by every geometry type (see below). |
| `meshObject.cpp` | `HdHouCyclesMeshObject` | A `ccl::Mesh` plus its object set: triangulation, normals, UVs, displayColor, subdivision, material. Used by meshes and implicit surfaces. |
| `mesh.cpp` | `HdHouCyclesMesh` | `HdMesh` prim; forwards to `HdHouCyclesMeshObject`. |
| `implicit.cpp` | `HdHouCyclesImplicit` | sphere, cube, cone, cylinder, capsule, plane. Generates mesh points with UsdImaging's mesh generators and goes through `HdHouCyclesMeshObject`. Plane has no legacy adapter, so its parameters are read from the scene-index data source. |
| `primvars.cpp` | `readGenericPrimvars()` | Reads the numeric primvars shaders may ask for by name and writes them as Cycles attributes (meshes, Catmull-Clark meshes, implicit surfaces, curves, points). |
| `curves.cpp` | `HdHouCyclesCurves` | `HdBasisCurves` (and `nurbsCurves`, tessellated by `nurbs.cpp` first) to `ccl::Hair` (round tubes) with an object set, plus a `ccl::PointCloud` with its own object set for the spheres on the keys of linear curves and the ends of NURBS curves; with `karma:object:curve_style` 0 or 2 the keys become a ribbon mesh through `HdHouCyclesMeshObject`. |
| `nurbs.cpp` | `HdHouCyclesNurbsPatch`, `nurbs::*` | NURBS evaluation, `nurbsPatch` tessellated into a quad mesh (trim curves by winding rule), `nurbsCurves` polylines. Both read the scene-index data source: they have no legacy delegate path. |
| `points.cpp` | `HdHouCyclesPoints` | `HdPoints` to `ccl::PointCloud` (spheres, radius = width / 2), or to disc meshes with `karma:object:point_style` 0 / 2. |
| `instancer.cpp`, `instancing.cpp` | `HdHouCyclesInstancer`, `readInstances()` | Computes instance transforms for the PointInstancer (and native instancers), including nested ones; since M9 also the transforms over the shutter and the flattened per-instance primvars. `readInstances(prim, delegate)` is the one place the rprims ask the instancer. |
| `objectDefaults.cpp` | `ObjectDefaults`, `objectSetting()` | Karma's default geometry settings (`karma:object:*` on the render settings) and `overrideobject`: every per-object property is read through `objectSetting()` (override, the prim's own value, the default). |
| `objectProps.cpp` | `readObjectProps()`, `parseRenderVisibility()` | Per-object ray visibility and holdout mode (`cycles:object:*` and Karma's names), applied by the object set. |
| `material.cpp` | `HdHouCyclesMaterial` | Material sprim; builds a `ccl::ShaderGraph` from an `HdMaterialNetwork2`. |
| `cyclesNodes.cpp` | `cyclesNodes::*` | Cycles' own shader nodes (`info:id` `cycles:<node>`): builds the `ccl::ShaderNode` from the authored parameters; list in [cycles_native_nodes.md](cycles_native_nodes.md). |
| `mtlxGraph.cpp` | `mtlxGraph::*` | MaterialX definitions that are node graphs in Houdini's libraries (patterns, colour space transforms, `unifiednoise`...), read once and expanded by `material.cpp` into mapped nodes. |
| `oslShader.cpp` | `oslShader::*` | OSL shaders (source or `.oso`) and the MaterialX definitions generated through MaterialXGenOsl, with `cycles:shading_system osl`. See [osl.md](osl.md). |
| `skyAtmosphere.cpp` | `HdHouCyclesSkyAtmosphere` | Karma's Sky Atmosphere (`karmaSkyAtmosphere` rprim): Rayleigh / Mie / ozone model computed into a latitude-longitude image that becomes the world, and the transmittance that dims the distant lights. |
| `volume.cpp` | `HdHouCyclesVolume` | `UsdVolVolume` as a `ccl::Volume` (or a `ccl::Mesh` when the fields are level sets), with an object set. |
| `field.cpp` | `HdHouCyclesField` | `openvdbAsset` bprim: loads one grid of a `.vdb` file as a Cycles image (`VDBImageLoader`). |
| `light.cpp` | `HdHouCyclesLight` | UsdLux lights as `ccl::Light`; the dome light provides the world shader. |

Supported Hydra types (from `renderDelegate.cpp`): rprims `mesh`, `basisCurves`, `nurbsCurves`, `nurbsPatch`, `points`, `volume`, `sphere`, `cube`,
`cone`, `cylinder`, `capsule`, `plane` and Karma's `skyAtmosphere` (no geometry: it becomes the world); sprims `camera`, `material`,
`extComputation` (UsdSkel skinning, evaluated in `mesh.cpp`), `domeLight`, `distantLight`, `diskLight`, `rectLight`, `sphereLight`,
`cylinderLight` and `light` (Houdini's `PortalLight` and `KarmaSkyDomeLight` arrive under that name; their material network says which);
bprims `renderBuffer`, `openvdbAsset` and Houdini's own field types. No `lightFilter` sprims: Karma's light filters are read from the
light's own material network (`light.cpp`). No render-settings prims: the settings arrive through `SetRenderSetting`.

### ObjectSet: one place for transforms, visibility and instancing

Every geometry type owns a `HdHouCyclesObjectSet` (extracted in commit "Extract object set shared by all
geometry types"). It holds the geometry pointer and a vector of `ccl::Object`. On `sync()` it creates or
deletes objects so that there is one object when the prim has no instancer, or one per instance transform
otherwise. All instances share the same `ccl::Geometry`. It also pushes, per object:

- visibility: `0` when the prim is hidden or its render tag is not included, otherwise the ray mask of `ObjectProps` (`~0u` by default, M9; an instance may override it),
- `use_holdout` / `is_shadow_catcher` from the holdout mode (M9, per instance too),
- per-instance colour, attributes (`Object::attributes`) and light group (M9, from `ObjectInstances::overrides`), and the motion steps of instance transforms,
- the constant object colour (used by the default surface, see "displayColor"),
- the transform (`scale(metersPerUnit) * convert(localToWorld [* instanceTransform])`),
- light-link receiver set and shadow-link blocker set.

The session keeps a set of all registered object sets so it can re-sync them when the included render tags
or the light-linking assignment change.

### displayColor and the default surfaces

The session creates three shaders: `default_background` (grey), `default_surface` (tinted by the Object Info
colour, i.e. the constant displayColor) and `displayColorSurface` (tinted by a mesh/curve attribute called
`displayColor`). Both surfaces are what `cycles:match_karma_default_shader` asks for (`HdHouCyclesSession::defaultSurface`):
Karma's, a diffuse of 0.4 x the colour plus a colourless Phong gloss (`PhongBsdfNode`, core patch 0020), white where the object has no displayColor (the
`__geomcolor_fallback` attribute), or Cycles' plain diffuse of the colour. Meshes, curves and points whose
displayColor is not constant write it as a per-corner (meshes) or per-key (curves) attribute and use
`displayColorSurface`. A bound material overrides all of that. A material whose surface terminal cannot be built,
and a geometry light without a material, use the same default surface.

### Material translator

`HdHouCyclesMaterial::Sync` runs when `DirtyResource` or `DirtyParams` is set. It converts the Hydra
resource to `HdMaterialNetwork2` and runs `GraphBuilder`, which maps node type ids to Cycles nodes. There is
one `ccl::Shader` per material (a material with both a surface and a volume terminal gets a second, volume-only
shader for Volume prims); editing replaces its graph with `set_graph()` so mesh bindings stay valid. Shaders of
removed materials are deleted once no geometry uses them.
Unknown node ids are reported once with `TF_WARN` and replaced by default values. The node list is in
[features.md](features.md). The delegate returns `{cycles, kma, mtlx, <universal>}` from `GetMaterialRenderContexts()`, Karma's preference
for `kma` first; without `mtlx` Hydra only hands over the UsdPreviewSurface network, and Hydra hands over the whole first
context that has any output (so universal outputs that are only AOVs must come after `kma`).

The `surface`, `volume` and `displacement` terminals are read (`ND_displacement_*`, `kma_displacement` and UsdPreviewSurface's
`displacement`; `mesh.cpp` picks the method and dices). Volume nodes (`kma_volume`,
`ND_volume`, `ND_*_vdf`, `ND_uniform_edf`) become Absorption / Scatter / Emission closures joined by Add Closure.
`HdHouCyclesMaterial::hasVolume()` tells volume prims whether to use the material's shader or the default smoke.
A material with only a volume terminal builds no surface (unlike one with neither, which falls back to the
diffuse look), so a mesh bound to it is transparent and only encloses the medium (scene fog).

### Volumes

`HdHouCyclesVolume` reads `GetVolumeFieldDescriptors()`, looks up each field bprim and puts its image handle in
a voxel attribute of the `ccl::Volume` (standard attribute for density/color/flame/heat/temperature/velocity,
named otherwise). Cycles builds the bounding mesh itself from the grids (`create_volume_mesh`) and applies the
grid's index-to-world transform; the object transform is the usual `scale(metersPerUnit) * localToWorld`.
Attributes are added without asking `need_attribute()`: the shader's attribute requests are not known until
its first update. If every field is a level set (`GRID_LEVEL_SET`), the prim instead becomes a `ccl::Mesh`
from `openvdb::tools::volumeToMesh` (world-space points) and uses the surface of the bound material.
Cycles was built with OpenVDB support from Houdini's `libopenvdb_sesi` (`WITH_CYCLES_OPENVDB`), so no
Cycles rebuild was needed. Scene fog is a mesh with a volume-only material; there is no world volume.

### Lights

`HdHouCyclesLight` creates a `ccl::Light` per UsdLux light: dome becomes `LIGHT_BACKGROUND`, distant
`LIGHT_DISTANT`, disk and rect `LIGHT_AREA` (disk with `ellipse`), sphere and cylinder `LIGHT_POINT` or
`LIGHT_SPOT` (when a cone angle is authored; a cone of 90 degrees or more restricts nothing). A cylinder light is
an open emissive tube mesh along X (no caps) at half the radiance of a surface emitter, hidden from shadow rays
and from the camera unless visible; with an IES file or a cone it falls back to a sphere light. Rect and disk
lights do the cone and `shaping:focus` in their shader. Houdini's `PortalLight` (an area light with `is_portal`) and `KarmaSkyDomeLight` (a dome whose colour is a Hosek-Wilkie Sky Texture, mixed with the ground colour under the horizon) arrive as a generic `light` sprim and are told apart by the material network's node identifier (`meshlight.h` reads their inputs). Meshes, implicit surfaces and volumes with `LightAPI` are geometry lights: the mesh object gets an Emission shader (`HdHouCyclesMeshObject::setEmission`), a volume keeps its own emission, and both count as lights for the grey default world. Karma's gel light filters scale the light's colour and ray types; `single_sided` off adds a second light facing the other way and `shadow:color` a second light that casts no shadow. Each light has its own `ccl::Shader` (Emission or
Background node); colour temperature (Blackbody), light textures (dome and rect only) and IES are inserted into
that graph. See lessons.md for the unit calibration.

The world: `HdHouCyclesSession::updateScene()` (called from `CommitResources`) picks the first
`LIGHT_BACKGROUND` light and uses its shader as the world. The world is set to transparent unless the dome has
`visibleInPrimaryRay`, because Karma does not show a dome to the camera. Without a dome the world is a grey
0.5 background (also transparent to the camera), which turns black as soon as any other light exists.

### Light and shadow linking

Hydra 2 does not compute linking categories by itself. `plugin.cpp` registers an
`HdsiLightLinkingSceneIndex` for the renderer name "Cycles" (inserted at the end of the chain, for the light
and geometry prim types listed there). The prims then report `GetCategories()`, which `ObjectSet` stores.
Lights report their `lightLink`/`shadowLink` collection tokens through `GetLightParamValue`.

Cycles wants small integer sets, so `HdHouCyclesSession::updateLinks()` groups objects by the sorted list of
relevant collections they belong to; each distinct membership becomes one set index (up to 63 sets; with 64
or more sets, or no collections at all, linking is disabled and everything uses set 0). Each light then gets a
64-bit mask of the sets whose membership contains its collection (`set_light_set_membership` and
`set_shadow_set_membership`); objects get `receiver_light_set` / `blocker_shadow_set`. It runs on the next
`updateScene()` after anything marked links dirty.

## Data flow of one sync and render

1. Houdini (Solaris viewport or `husk`) creates the delegate through the plugin, with the initial render
   settings. The constructor builds the session (the device of `cycles:device` -- CPU, CUDA or OptiX, see [gpu.md](gpu.md) -- and `threads`, read from settings) and applies the
   remaining settings through `SetRenderSetting`.
2. The Hydra render index syncs dirty prims, the rprims in parallel. A geometry `Sync` has two parts: first it reads
   everything from Hydra into the prim's own data (topology, points, primvars, transforms, instances, object
   settings) without any lock; then it takes a `SceneLock` (locks `ccl::Scene::mutex`), creates or fills the Cycles
   nodes and tags them for update. Reading is nine tenths of the sync of a small mesh, so prims no longer wait for
   each other while they read (`tools/bench_sync.sh`; see "Threading and the scene mutex"). Volumes, lights and
   materials still hold the lock for the whole of their `Sync`.
3. `CommitResources` calls `session->updateScene()`: re-computes light linking if dirty, and, if the light
   manager needs an update or the world was never set, selects the world shader (see Lights).
4. `HdHouCyclesRenderPass::_Execute` runs. It does `scene->mutex.try_lock()`; if prims are still being
   synced, the whole update part is skipped for this call. When the lock is obtained it:
   - updates the render tags (a change resets the render),
   - syncs the AOV bindings if they differ: `resolveAov()` (`aov.cpp`) turns each binding into an `AovSpec` (Cycles
     passes to sum, post-processing, Cryptomatte layer, primvar), all Cycles passes are deleted and one pass per
     distinct part is created, plus the Cryptomatte layers and the film's Cryptomatte depth; AOVs Cycles cannot
     write are left empty with a warning on stderr. A motion vector AOV switches the session to "motion pass" mode
     (shutter -1..+1 frame, blur off) and a change of primvar AOVs rebuilds every material (they carry the AOV Output
     nodes: `HdHouCyclesMaterial::rebuild`),
   - takes the framing (data/display window) from the render pass state, falling back to the viewport,
   - applies the camera,
   - if `scene->need_reset()`, the render tags changed, or the delegate's render settings version changed, marks
     the buffers not converged, builds `BufferParams` from the framing and calls `session->reset()`.
   Then it unlocks, calls `session->start()` (a no-op if the render thread runs), and finally `session->draw()`.
5. The Cycles session thread renders and calls `HdHouCyclesOutputDriver::update_render_tile` for intermediate
   updates and `write_render_tile` at the end. Both read the passes of each bound AOV through `tile.get_pass_pixels`,
   apply its post-processing (stage units, ids, motion, Cryptomatte preview, sample count) and copy it into the
   bound `HdHouCyclesRenderBuffer` (`Map`, `WritePixels`, `Unmap`). The final tile also writes the Cryptomatte
   sidecar manifests; `GetRenderStats` carries the Cryptomatte header attributes.
6. Hydra asks `IsConverged()` on the pass, which asks every bound render buffer. `husk` keeps calling
   `_Execute` until the pass is converged; the Solaris viewport keeps updating while it is not.

## Threading and the scene mutex

`HD_HOU_CYCLES_SYNC_TIMING=1` makes the delegate print, at every render start, how long prims held the scene lock while they
synced and how long the whole sync took (`tools/bench_sync.sh`, [benchmark.md](benchmark.md#sync-time-1180-and-after)).

- Hydra prim `Sync` calls run on the calling (Hydra) threads. The Cycles session thread is separate.
- `ccl::Scene::mutex` guards the Cycles scene. Cycles' own session thread holds it while it updates the scene
  before rendering (`Session::run_main`), so every delegate write to scene nodes happens under `SceneLock` /
  `session->updateScene()`'s `thread_scoped_lock`, and the render pass uses `try_lock` so that it never blocks
  the Hydra thread waiting for Cycles.
- What a geometry `Sync` does before it takes the `SceneLock` must not touch a Cycles node or change the session:
  it only fills the prim's own members (`HdHouCyclesMeshObject::prepare()` and the setters, `HdHouCyclesObjectSet`'s
  setters). `create()`, `commit()`, `setEmission()`, `setMaterialObject()`, the displacement and volume variants of a
  material and anything that registers with the session come after the lock. The two things prims tell the session
  while they read have their own protection: `markLinksDirty()` (an atomic flag) and `setViewDependent()` (a mutex).
  Instancers are read by several prototypes at once (`readInstances`), which only read what the instancer's own sync
  stored.
- `PrimvarScope` (primvars.h) keeps the primvar descriptors of the prim that is syncing for the length of its `Sync`
  (thread local): object and motion settings are primvars looked up by name, dozens of times per prim.
- `HdHouCyclesSession::_tileWritten` is a `std::atomic<bool>` written by the output driver on the session
  thread and read by the render pass.
- `HdHouCyclesRenderBuffer` has a mutex for writes and resizes (the output driver writes tiles from the session
  thread while Hydra may reallocate the buffer). Readers `Map()` it without the lock, so a viewport can show a
  buffer half way through a tile copy; whether that is ever visible has not been investigated.
- In husk the output driver hands unfinished tiles over only as often as keeps the hand-off under about 4 % of the
  render time (`HdHouCyclesOutputDriver::update_render_tile`); the final tile always goes, and a viewport gets
  every update Cycles asks for.
- Render passes share the session. The first render pass does `progress.reset()` and installs the output driver;
  the destructor of the last one calls `session->cancel(true)`. If the session is cancelled `_Execute` returns
  immediately ("cannot continue without recreating the session").
- Hydra does not re-sync prims when a bound material appears or goes, and does not sync prims whose render tag
  left the pass; change tracker marks do not reach scene index prims. So at the start of `_Execute` the render
  pass calls the prims' `Sync` directly (`resyncGeometry()`, and the lights and cameras).

## Unit handling (metersPerUnit)

Cycles works in meters; the delegate keeps geometry in stage units and applies the scale at the object level.

- Houdini always sends the render setting `stageMetersPerUnit` from the stage metadata (verified with `husk`
  in M1; it arrives after, and wins over, a setting authored on the render settings prim). The delegate stores
  it in the session (`metersPerUnit()`).
- Meshes, curves and points keep their vertices in stage units; the object transform is
  `scale(metersPerUnit) * localToWorld`. Subdivision dicing uses the same product (`set_subd_objecttoworld`).
- Lights: transform is `scale(metersPerUnit) * lightToWorld`; sizes (radius, width, height) are multiplied by
  `metersPerUnit`. Intensity is not rescaled.
- Camera: translation, sensor size (aperture times `GfCamera::APERTURE_UNIT` times `metersPerUnit`) and
  near/far clip are scaled; the orthographic view window is multiplied by `metersPerUnit`; the perspective
  window is normalised to height 2 and needs no scale.
- Covered by tests `M01_units` (stage in centimetres renders the same as the metre-based ortho scene).

`metersPerUnit` is read when a prim syncs. Changing `stageMetersPerUnit` after a render has started re-syncs every prim
through the render pass; changing the shutter settings re-samples only those whose transform or points vary in time
(`TimeSamples::animated`, `HdHouCyclesObjectSet::mayMove`). The up-axis is not handled anywhere in the delegate (Hydra/Houdini apply it in the
prim transforms); the internal plan lists an up-axis render setting as pending.

## Camera, lens and motion (M6)

- `HdCamera` values (focal length, apertures, focus distance) arrive **already in stage units** (USD's tenths of
  a unit are converted: `focalLength 50` with `metersPerUnit 0.01` shows up as 5, i.e. 5 cm). Cycles' aperture
  radius is `focalLength * metersPerUnit / (2 * fStop)`, the focus distance is `focusDistance * metersPerUnit`;
  `fStop 0`, `focusDistance 0` or an orthographic camera mean no depth of field.
- Motion: the shutter interval is `shutter:open/close` (frames) from the render settings. Cycles' ray time covers
  the whole array of motion steps uniformly, so every motion array (object, camera, mesh vertices) is resampled
  to an odd number of uniform steps over `[open, close]` with the middle step being the object itself. Transforms
  are interpolated decomposed (rotation stays rigid). Hydra's `SampleTransform` linearly interpolates matrices
  at the ends of the interval it is asked about, which shrinks rotating objects, so `sampleTransform()` asks for
  a wider interval and drops the synthetic end samples. `Integrator::motion_blur` is on only when the shutter is
  open and motion blur is not disabled.
- Deforming subdivision surfaces: Cycles cannot move the vertices it dices, so `rebuildRefined` runs the plain mesh code on a uniformly refined copy
  (`SubdRefiner`, OpenSubdiv through `PxOsdRefinerFactory`), swapping the mesh inputs for the refined ones during the rebuild.
- `aspectRatioConformPolicy`: husk's projection is always conformed with `expandAperture`; `applyCamera` recovers the camera's window and conforms it again with the policy.
- Shutter curve and rolling shutter are Cycles' camera sockets and act on ray time, so nothing else knows about them.
- Time: with no `startTimeCode` metadata Houdini 22's husk renders frame 0, Houdini 21's frame 1. Animated test
  scenes set `startTimeCode = endTimeCode = 1`.
- Crop / overscan: husk gives the delegate a buffer of the cropped size and the projection of the *whole* frame; the
  crop only exists in the `dataWindowNDC` setting. The delegate sets the Cycles buffer as `full_width =
  bufferWidth / ndcWidth`, offset by `ndcMin * full_width`, and the camera `full_width` to the same.
- Karma panoramic lenses come from the `lens_projection` of the `kma_physicallens` material bound to the camera (`HdCamera::Sync` reads `GetMaterialId` + `GetMaterialResource`; the delegate advertises the `kma` material context for that). Every `ccl::Camera` socket must be set once per `applyCamera` call: a value set and then overwritten inside the call marks the camera modified on every pass, resets the render and never converges.
- Panoramic lenses use the same axis fix as Blender (`tfm * (0,-1,0 / 0,0,1 / -1,0,0)`) so -Z is the centre of the
  image, and a 0..1 view plane.

## Coordinate conventions

- USD `GfMatrix4d` uses row vectors (`p * M`, translation in the last row). A Cycles `Transform` is three
  `float4` rows applied to column vectors (translation in `w`). `convertTransform()` in `util.h` transposes
  accordingly. When composing in row-vector order, the first transform to act is on the left:
  `local * instance`, `local * instancerTransform`.
- USD cameras look down -Z with +Y up. Cycles cameras look down +Z. `applyCamera` negates the camera
  matrix's Z axis column (`t.x.z`, `t.y.z`, `t.z.z`) and keeps translation. Orientation was verified against
  Karma with `M01_triangle` (+Y up).
- Triangle winding comes from `HdMeshUtil::ComputeTriangleIndices` on the plain path. On the subdivision path, `leftHanded` faces are reversed by hand. Winding/orientation of left-handed meshes has no dedicated test.
- Image row 0 is the top row for `husk` EXRs, and `check.py` scripts index pixels with `(0, 0)` top-left.
- Dome HDRI orientation: see lessons.md.
- Texture coordinates: `texCoord` float2 primvars (vertex or faceVarying) are passed through unchanged as Cycles UV maps named like the primvar; `M04_uv_texture` checks that the texture quadrants land where expected. For the rect light texture the U axis had to be flipped, see lessons.
- Instancing: Hydra's formula `T * R * S * X` (column vectors) is written for row vectors in
  `ComputeInstanceTransforms` (explicit matrix, scale, rotate, translate, then the instancer's own transform).
  Nested instancers multiply the inner transform by each outer one.

## How convergence is detected and why

`IsConverged()` on a Hydra render pass tells `husk` when to write the file and tells Solaris when to stop
refreshing. Cycles gives no direct "finished" event for a `Session` used with an output driver, so the delegate
combines two signals (`HdHouCyclesSession::isRenderFinished()`):

1. a tile was written (`_tileWritten`, set in `write_render_tile`), and
2. `session->progress.get_status()` reports `"Rendering Done"`.

Reasons, as found in M1 (the internal plan):

- `write_render_tile` is also called when the render is reset or cancelled (with a partial tile), so a tile
  write alone does not mean done.
- The sample counter is updated after that write, so the counter cannot be compared with the requested number
  of samples at that point.
- Adaptive sampling is on by default in Cycles and stops before the requested sample count, so
  "samples reached" would never fire.
- `Session::start()` on a finished session re-launches the session thread and zeroes the sample counter; the
  render pass therefore only calls `start()` if it just reset the session or the render is not finished.

`_resetConverged()` clears `_tileWritten` and the converged flag of every bound buffer whenever the session is
reset. After `_Execute`, if no reset happened and `isRenderFinished()` holds, all bound buffers are marked
converged. The adaptive-sampling settings are in [render_settings.md](render_settings.md).

## Not covered here

OpenGL interop does not exist: the output driver copies to CPU buffers only, on the GPU too. Houdini's viewport (Vulkan) reads the buffer with `Map()` and nothing found lets a delegate hand it a texture; the copy costs 1 to 2 % of the render time on the CPU and about 13 % on a GPU (`tools/bench_viewport_copy.py`; milestones/M1-core.md). GPU rendering: [gpu.md](gpu.md).
