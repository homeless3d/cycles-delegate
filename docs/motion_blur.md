# Motion blur against Karma 22

This page records how Karma 22 makes motion blur, case by case, and what the delegate does for each case. The render setting
**Match Karma Motion Blur** (`cycles:motion_blur_karma`) picks between two behaviours:

- **On (the default): Karma's way.** Wherever Karma and Cycles' own approach differ, the delegate does what Karma 22 does.
- **Off: Cycles' own way.** Velocity blur is more exact, the instances follow the stage, and `motion:blurScale` follows the
  USD rule.

Measured on 2026-11-10 with Houdini 22.0.466 (Karma CPU) against the delegate on Cycles 4.4.0.

## How it was measured

Each probe is a row of emissive unit prims on black: a quad, a sphere, a curve 0.5 wide, a NURBS curve or patch, or a point
instance.
- The camera is orthographic, 20 px per unit, 400 x 200 pixels.
- The shutter is one frame centred on frame 2: frames 1.5 to 2.5, ±1/48 s at 24 fps.
- Both renderers take 256 primary samples.

Over a black background, the alpha of a pixel is the fraction of the shutter during which the prim covers it. The profile of a
row, its alpha column by column, therefore shows the whole time distribution of the motion: where the prim went, and how long it
stayed there. It is not just the extent of the sweep.

**Karma's alpha is a real coverage.** Earlier tests compared only the extents of Karma's blur, because its alpha looked like a
hit mask. That was a sampling artefact. Karma's primary samples are `karma:global:samplesperpixel`, 9 by default, and those scenes
set only `pathtracedsamples`. With `samplesperpixel` at 256, Karma's profiles match the delegate's to within 0.01.

**A raw `color` render var makes Karma's alpha a hit mask again**, with 256 samples per pixel: a scene with a RenderProduct whose
RenderVar is `sourceName = "color"`, `sourceType = "raw"` gets an alpha of 1 wherever any sample hit (its colour is averaged as usual).
Scenes compared through their alpha leave the product to husk.

The tests now compare the profiles themselves: `tests/lib/blurrows.py` checks them against Karma 22 in blocks of 4 columns. The
probe generator is not in the repository. Its scenes became these tests:
- `M06_motionblur_karma_velocity`
- `M06_motionblur_blur_scale`
- `M06_motionblur_nurbs`
- `M06_motionblur_instance_karma`
- `M06_motionblur_sample_times`
- `M06_motionblur_camera_zoom`

The second gap pass of M6 (lights, primvars, subdivision, instancer scale) measured these, with the generator in
`tools/make_m6_motion_gap_scenes.py`: `M06_motionblur_lights`, `M06_motionblur_light_distant`, `M06_motionblur_primvar`,
`M06_motionblur_subd_limit`, `M06_motionblur_subd_displace`, `M06_motionblur_instance_blur_scale`. Where the shading of a lit
floor is compared, "Same" allows for the noise of both renderers (stated in each row).

## What Karma 22 does, and what the delegate does

In the tables below:
- "Same" means the profiles agree within 0.01 (the largest difference of a profile smoothed over 7 columns).
- "Karma's way" means the delegate matches only when the setting is on.

### Transform and deformation from time samples

| Case | Karma 22 | Delegate |
| --- | --- | --- |
| Transform, 2 or 3 stage samples | Interpolates between the samples (rotation keeps its size; Linear Blur style lerps the matrices) | Same |
| `points` samples (meshes, subdivision surfaces, points, round curves, ribbons) | Linear between samples | Same |
| `xformsamples`, `geosamples` with `samplesfromstage` off | That many uniform samples, interpolated from the stage | Same |
| Stage samples at uneven times inside the shutter (for example 1.5, 1.6, 2.5) | **Spreads them evenly over the shutter**, whatever their times. It takes the values at the shutter's ends (a transform's rigidly interpolated, also with Linear Blur) and every sample inside, and gives each segment the same time (meshes, transforms, points, curves) | Karma's way. In Cycles' own way, each sample keeps its own time: the motion steps are placed on the samples, up to 33 steps |
| Samples only inside the shutter (1.75 and 2.25) | Holds still at the first and last sample: a third of the shutter at each end | Karma's way. Cycles' own way: a quarter at each end, the real times |
| `normals` samples of oriented ribbons | Blurred | Same |
| `widths` samples of curves and ribbons | **Not blurred**: the frame's width | Same, in both ways |
| `widths` samples of points (spheres) | **Blurred**: the radius changes over the shutter | Same, in both ways |
| NURBS curves and patches, `points` samples | Blurred | Same, in both ways: the control points are sampled and the curve or surface is evaluated at every motion step |
| Primvar samples (`displayColor` red, green, red over frames 1 to 3) | **Blurred**: the colour is mixed over the shutter (a quarter red and three quarters green where the frame is pure green) | **Read at the time of the ray**, in both ways (core patch 0034): a `displayColor`, uv map or primvar of 1 to 4 floats that changes gets copies at uniform times over the shutter (one for each motion step, 3 to 17), interpolated at the ray's time by the kernel: meshes (also diced by Cycles or refined on the CPU), curves (tubes, caps, ribbons) and points (spheres, discs). Still prims: Karma 22's colours within its noise (`M06_motionblur_primvar`); prims that slide while their colour, a primvar the material reads or their `st` changes are red at the start of their sweep and green at its end, Karma 22's red share within 0.01 to 0.04 (`M06_motionblur_primvar_moving`, `M06_motionblur_primvar_curves`, `M06_motionblur_primvar_subd`) |

### Velocity and acceleration blur (`karma:object:vblur`)

| Case | Karma 22 | Delegate |
| --- | --- | --- |
| `velocities`, vblur 1: meshes, subdivision surfaces, points, curves, ribbons, NURBS curves and patches | Linear over the shutter, in units per second over `timeCodesPerSecond` | Same |
| vblur on **and** `points` samples | **Ignores the samples**: only the velocities count (as Karma's help says) | Karma's way. Cycles' own way takes the samples first |
| `accelerations`, vblur 2 | **Evaluates `x + v t + a t²/2` at `geosamples` uniform times** (2 unless authored: open and close) and goes **linearly** between them. With 2 samples the parabola becomes a straight segment | Karma's way (`geosamples` 2, 3, 5 measured). Cycles' own way follows the parabola through 9 steps |
| vblur with `geosamples` 1 | Velocity blur still on | Same |
| vblur 2 with no `accelerations` | As vblur 1 | Same |
| Stage `timeCodesPerSecond` 48, `framesPerSecond` 24 | Velocities per second of time codes | Same |
| Shutter 0 to 1 (forward) | | Same |

### Instances (`PointInstancer`)

| Case | Karma 22 | Delegate |
| --- | --- | --- |
| `positions` samples, `instance_samples` not authored | **Two samples**, at open and close: a path 0 → 4 → 0 over the shutter does not blur | Karma's way. Cycles' own way follows the stage's samples |
| `instance_samples` N | N uniform samples of the motion, at their real times | Same |
| `velocities`, `instance_vblur` 1 | Linear | Same |
| `accelerations`, `instance_vblur` 2 | Linear between `instance_samples` samples (2 by default) | Same (Karma's way). Cycles' own way, with `instance_samples` unauthored: the parabola |
| `angularVelocities` (degrees per second), `instance_vblur` 1 | Turns each instance about its origin, after its orientation | Same, in both ways (it was ignored before) |

### `motion:blurScale` (UsdGeomMotionAPI)

| Case | Karma 22 | Delegate |
| --- | --- | --- |
| Transform, `points` samples, Points, curves | Scaled: 0.5 halves the blur | Same, in both ways |
| PointInstancer positions | Scaled, **when the instancer has the MotionAPI**: without the API schema Karma 22 ignores `motion:blurScale` | Same on Houdini 22: its UsdImaging hands the instancer's `motion:blurScale` over when the API is applied (`M06_motionblur_instance_blur_scale`, profiles within 0.001). Velocities stay unscaled in Karma's way, as Karma. **Not on Houdini 21**: its UsdImaging leaves the attribute out, and its scene index has no UsdPrim to read it from (the prim origin holds the scene path only) |
| Velocity blur | **Not scaled** | Karma's way. Cycles' own way scales it, as the USD schema says |

### Camera and lights

| Case | Karma 22 | Delegate |
| --- | --- | --- |
| Camera transform samples | Blurred | Same (M06_motionblur_camera) |
| Focal length (and vertical aperture) samples | **Zoom blur** | Same, in both ways: Cycles' perspective motion between the field of view at the shutter's open, the frame and the close (`fov_pre`, `fov_post`). Cycles interpolates the projected point linearly, so a zoom that is not linear in 1/focal differs slightly (0.027 on `M06_motionblur_camera_zoom`). Perspective cameras only |
| A moving light: a sphere or rect light that slides, a spot that swings, a rect light that tilts, a distant light that turns | **The light moves over the shutter**: the lit spot is smeared, and the shadows move with it | Same, with **core patch 0021**: a Cycles light gets motion steps, read at the time of the ray wherever it is sampled, hit, or weighed in the light tree. `M06_motionblur_lights`: the profile along each floor has Karma's shape within 0.013 to 0.049 on average (at most 9 % of the peak) and its level within 2 %, where still lights miss by 0.49 to 0.77. `M06_motionblur_light_distant` (a sun turning 90 degrees over the shutter, a sphere and its shadow): within 0.002 on average in 16 pixel blocks. The tube of a cylinder light and the card behind a visible light move with it. Not for dome lights and portals |

### Volumes

Karma's default velocity blur for volumes is **Lattice Deformation** (`volumevblurmode`, an int: 0 Lattice Deformation, 1 Lookup Offset).
Cycles has only the lookup offset, which advects the lookup position by the velocity at the time of the ray: the volume is averaged over
the shutter. Since the fourth gap pass the delegate sweeps the grids instead (Match Karma Motion Blur, below).

Measured on `M05_vdb_velocity` with the absorption lowered to 0.5 so that Karma 22 does not render it opaque (a box 0.9 wide moving
2 units over the shutter, 256 samples):
- The still box: transmittance 0.64 in both (analytic exp(-0.45)).
- The blurred box: Karma keeps the transmittance of the still box (0.63 to 0.69) over the whole swept range, 2.9 units; Cycles, like
  the analytic time average, goes from 0.84 in the middle (covered half the shutter at any point) to 1 at the ends of the sweep. The
  swept range is the same.
- `primvars:karma:object:volumevblurmode` 0 and 1 (as ints; the string `"Lookup Offset"` of the first measurement is not read) give
  Karma the same picture as the default.
- With husk's default product (a scene without a RenderProduct) Karma 22 gives the mean over the shutter instead, as Cycles' lookup
  offset: 0.73 in the middle of the sweep (`M06_motionblur_volume` without its product). With a product, as the Karma Render Settings LOP
  writes, the dense sweep above.
- A density ramp along the motion (0.2 to 1, `M06_motionblur_volume`): the leading end of the sweep shows the ramp's light side as it
  passes, the rest between the mean of the densities that pass and the densest one.
  A velocity sheared across the box: Karma sweeps each row by a smoother velocity than the grid's (a row of zero velocity still sweeps
  0.3 units either side).
- How: Karma 22 moves a coarse lattice of cells over the volume (about ten density voxels a cell at the default lattice quality 0.1, its velocity filtered over a cell) and a lookup takes a cell that holds the point at some time of the shutter, not the ray's; the lattice's velocity is coarser than the grid's.

The delegate (`HdHouCyclesField::sweptHandle`, with Match Karma Motion Blur) sweeps every scalar grid of a volume with vblur along the
velocity found at each voxel, from the shutter's open to its close (in seconds, times `volumevblurscale`), in steps of half a voxel,
keeping at each voxel the mean of the values that pass it over the times they are there (each step weighted by the time it stands for);
the lookup offset is then off. Box: Karma 22's swept extent within 1 px and its transmittance within 0.05; ramp within 1 px and 0.16, shear
within 3 px and 0.22 (Karma's cell choice and coarser velocity, above). Cycles' own way (the setting off) keeps the lookup
offset. Vector grids other than the velocity are not swept.

## The setting

`cycles:motion_blur_karma` (Render Settings, Camera folder, "Match Karma Motion Blur"; default on). A change re-samples the
moving prims, as a shutter change does.

| | On (Karma's way) | Off (Cycles' own way) |
| --- | --- | --- |
| vblur with `points` samples | Velocities only | `points` samples first |
| Accelerations | Linear between `geosamples` (`instance_samples`) uniform samples | The parabola, 9 steps |
| `instance_samples` not authored | 2 | The stage's samples |
| Stage samples inside the shutter | Evenly spread | At their times |
| `motion:blurScale` on velocity blur | Ignored | Applied |

Everything else is the same in both ways:
- `motion:blurScale` on transforms and samples;
- point widths;
- NURBS;
- angular velocities;
- zoom;
- moving lights;
- primvars that change, read at the ray's time.

Volumes with velocity blur: Karma's way sweeps the grids at full density, Cycles' own way displaces the lookups (the mean over the
shutter).

## Production caches

Found at scale in the production QA campaign:

| Case | Delegate |
| --- | --- |
| Skinned meshes (UsdSkel) | Hydra hands their points over as the output of the skinning computation (an ext computation). The delegate runs it at the times of the skeleton's animation over the shutter and blurs the points as `points` samples, in both ways: a joint that turns 60 degrees a frame sweeps the fan Karma 22 sweeps (`M06_motionblur_skel`). Before, the computation ran at the frame alone: no deformation blur |
| More than 17 samples inside the shutter (a cache written every substep) | Every sample is read, and they are thinned evenly over the whole shutter to 17 (17 motion steps). Hydra fills no more samples than the room it is given: the first 16 alone used to be taken, and the motion held still for the rest of the shutter (`M06_motionblur_dense_samples`). Transforms are read up to 64 samples and instancers 16, also spread over the whole shutter |
| Samples that are all the same (a SOP Import of a sim writes every attribute of every piece on every frame) | No motion: no motion steps, no motion BVH, no copies of a primvar (`M06_motionblur_static_samples`) |
| Motion steps of deformation | One on every sample: three for a sample a frame and a centred shutter (open, the frame, close), as Cycles goes linearly between steps as the samples do. More only when the samples do not fall on a uniform grid of steps (Cycles' own way with uneven times: 2 n - 1). Transforms keep 2 n - 1, as rotations are interpolated between steps |

The render statistics (husk writes them into the EXR header) count the motion a scene carries: `motionObjects` (objects with motion
transforms), `motionGeometry` (geometry with motion steps), `motionStepsMax` and `motionVertexSteps` (vertex positions stored for the steps
other than the frame's).

## Subdivision surfaces that deform

**Since the third gap pass of M6, Cycles dices it** (core patch 0026, host code). Cycles 4.4 could not move the vertices it dices (a TODO for
`ATTR_ELEMENT_VERTEX_MOTION` in `Mesh::tessellate`): the patch gives it the motion steps of the control points as a subdivision attribute, refines
every step with the refiner and patch table of the frame, and evaluates each step's patch at every vertex it dices (point and normal). So a
moving surface is diced as a still one, adaptively, at the dicing rate in pixels. `M06_motionblur_subd_adaptive`: a close-up of a cube's edge
(480 px per unit) that moves by its points gives the image of the same cube moved by a transform to 0.0000 on average (its silhouette within
0.01 px), where the fixed level 3 of 1.16 puts the silhouette 1.95 px off; Karma 22's silhouette within 0.21 px. The kernel object's vertex
count and primitive type are written again once the surface is diced (they were written before: shading took the frame's triangle at a hit on
the moving one, a uniform dome came out a quarter darker).

The CPU refinement below is still used when `primvars:cycles:object:subd_motion_level` asks for a fixed level, and for the `none` boundary rule
(Cycles' OpenSubdiv has none). There a Catmull-Clark mesh whose `points` change over the shutter is refined on the CPU (`SubdRefiner`,
OpenSubdiv) and rendered as a plain mesh with motion steps. Since the second gap pass of M6:
- **Limit surface.** The refined vertices are put on the limit surface with OpenSubdiv's limit masks (`PrimvarRefiner::Limit`), in every
  motion step. The vertices of a uniform refinement are control points, outside a convex surface: at level 2 a cube drew 1526 pixels
  against the 1420 of the same cube diced by Cycles; on the limit surface 1388 (its facets are inscribed), 1414 at level 3.
- **Normals.** The mesh is shaded with the limit normals, split along the creases that are still sharp at the refined level. A cube with
  every edge creased now differs from the diced one by 0.0019 per pixel (0.0160 before, the creases shaded smooth).
- **True displacement.** Cycles displaces the vertices of a plain mesh, so a surface with true displacement is refined further (up to
  level 5, about 1.2 million quads). A plateau texture on a plane that moves gives the alpha of the diced plane that moves by a transform
  within 0.003 (0.017 at 1.15.0's level 3) and Karma 22's within 0.001 (`M06_motionblur_subd_displace`).

A linear subdivision (true displacement on a mesh that is not a subdivision surface) has no patches to move: its diced vertices keep their
position, as before.

`M06_motionblur_subd_limit` compares a moving cube with the still one, smooth and creased, and with Karma 22.

## What stays different, and what it would take

- Karma 22 holds a later colour sample on a deforming mesh whose `points` have a sample where the colour has none (not copied: the
  interpolation is the USD one).
- **Volume lattice deformation**, beyond a uniform velocity: Karma's lattice picks a cell at some time of the shutter and carries a
  coarser velocity (see Volumes above): a density ramp differs by up to 0.16 in transmittance inside the sweep, a sheared velocity by 3 px at the
  ends; which cell and time a lookup gets in Karma depends on the order its acceleration structure is searched, which is not reproduced. Vector grids are not swept.
- **A PointInstancer's own `motion:blurScale` on Houdini 21.** Houdini 21's UsdImaging does not hand it to render delegates, and its scene index
  has no UsdPrim to read it from. Houdini 21's Karma ignores it as well (measured 2026-11-12: its positions row of
  `M06_motionblur_instance_blur_scale` sweeps px 152 to 248, the full blur, as the delegate's 150 to 249): a gap of Houdini 21, not matched.
- **The middle motion step.** In Karma's way an acceleration sampled at 2 (or an even number of) `geosamples` puts the frame's step halfway between two samples. That is where Karma's straight segment is at the frame. Shading and the `P` AOV at the frame therefore see that position, not the parabola's.
