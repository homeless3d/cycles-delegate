# Benchmark: Karma vs Cycles

Wall time and image difference of Karma CPU (`BRAY_HdKarma`) and the Cycles delegate 1.8.0 (`HdHouCyclesPlugin`, CPU, build
of main at 1c9aaeb) on ten of the test scenes, measured with `tools/benchmark.sh` on Houdini 21.0.440 and 22.0.466 on
2026-11-09. Raw numbers: [benchmark_data/h21.json](benchmark_data/h21.json), [benchmark_data/h22.json](benchmark_data/h22.json).
An earlier run (0.5.0, 2026-11-06) is in the git history of this file; it differs where the delegate changed (see below).

These timings predate the `-O3 -march=x86-64-v3 -mtune=native` build flags of 1.15.0 (see [building.md](building.md)); they have not been measured again.

Reproduce: `tools/benchmark.sh /opt/hfs21.0 --samples 64 --scale 8 --repeat 3` (needs `tools/build.sh` first).

## Setup

- CPU only, both renderers use all threads.
- Each scene is wrapped in a layer that overrides the scene's RenderSettings prim: resolution x8 (the test scenes
  are 32 to 192 px wide, which only measures start-up) and 64 pixel samples. Cycles gets `samples`; Karma gets
  `convergence_mode = "Path Traced"` and `pathtracedsamples = 64`, a fixed sample count (Karma's default "Automatic"
  mode stops early). **Since the render settings of M8 the delegate reads Karma's `convergence_mode` too and anything but
  `Variance` switches Cycles' adaptive sampling off, so both renderers now take exactly 64 samples per pixel.** (The 0.5.0 run
  let Cycles stop early.) Karma's run time scales with the sample count (5.3 s at 4 samples, 91 s at 256 on `M04_standard_surface`), so its setting is honoured.
- Time is the wall clock of the whole `husk` process, best of 3. Start-up (empty scene, 1 sample, best of 3):
  Houdini 21 Karma 1.92 s / Cycles 1.64 s; Houdini 22 Karma 1.79 s / Cycles 1.42 s. CPU is user + system time of
  the cheapest run.
- Image difference: mean absolute error (MAE) over RGBA and PSNR between the two linear EXRs; PSNR peak is
  max(1, brightest Karma pixel). PSNR below about 30 dB means visibly different images.

## Houdini 21.0

| Scene | Karma wall (s) | Cycles wall (s) | Cycles / Karma | Karma CPU (s) | Cycles CPU (s) | MAE | PSNR (dB) | mean RGB Karma / Cycles |
|---|---|---|---|---|---|---|---|---|
| M01_triangle | 3.32 | 2.36 | 0.71 | 12.6 | 8.4 | 0.0162 | 24.1 | 0.024 / 0.043 |
| M02_subdiv | 4.06 | 8.42 | 2.08 | 20.0 | 36.0 | 0.0714 | 15.7 | 0.146 / 0.235 |
| M02_instancer | 4.41 | 4.62 | 1.05 | 11.7 | 20.7 | 0.0248 | 20.1 | 0.052 / 0.082 |
| M03_sphere | 2.33 | 2.46 | 1.06 | 5.2 | 9.8 | 0.0049 | 42.3 | 0.181 / 0.181 |
| M03_dome_hdri | 6.24 | 4.48 | 0.72 | 39.7 | 24.6 | 0.0401 | 17.3 | 0.048 / 0.058 |
| M04_standard_surface | 20.72 | 5.08 | 0.25 | 150.9 | 37.3 | 0.0704 | 19.4 | 0.355 / 0.330 |
| M04_mtlx_texture_ops | 16.35 | 9.54 | 0.58 | 121.4 | 32.7 | 0.0174 | 27.3 | 0.106 / 0.105 |
| M05_vdb_fire | 3.84 | 5.86 | 1.53 | 5.2 | 24.2 | 0.0076 | 33.6 | 0.057 / 0.056 |
| M06_dof | 6.76 | 7.11 | 1.05 | 25.1 | 25.2 | 0.0398 | 16.7 | 0.040 / 0.011 |
| M06_motionblur_xform | 6.49 | 5.40 | 0.83 | 38.2 | 29.8 | 0.0455 | 16.4 | 0.053 / 0.021 |

## Houdini 22.0

| Scene | Karma wall (s) | Cycles wall (s) | Cycles / Karma | Karma CPU (s) | Cycles CPU (s) | MAE | PSNR (dB) | mean RGB Karma / Cycles |
|---|---|---|---|---|---|---|---|---|
| M01_triangle | 3.15 | 2.19 | 0.70 | 11.6 | 8.2 | 0.0162 | 24.1 | 0.024 / 0.043 |
| M02_subdiv | 3.99 | 5.07 | 1.27 | 20.1 | 34.7 | 0.0714 | 15.7 | 0.146 / 0.235 |
| M02_instancer | 3.06 | 3.36 | 1.10 | 10.7 | 19.9 | 0.0248 | 20.1 | 0.052 / 0.082 |
| M03_sphere | 2.31 | 2.21 | 0.96 | 5.1 | 9.8 | 0.0049 | 42.4 | 0.181 / 0.181 |
| M03_dome_hdri | 5.99 | 3.74 | 0.63 | 39.4 | 24.4 | 0.0410 | 17.2 | 0.048 / 0.058 |
| M04_standard_surface | 21.30 | 5.71 | 0.27 | 161.6 | 37.3 | 0.0705 | 19.3 | 0.355 / 0.330 |
| M04_mtlx_texture_ops | 15.03 | 4.55 | 0.30 | 121.8 | 31.7 | 0.0174 | 27.4 | 0.106 / 0.105 |
| M05_vdb_fire | 2.11 | 5.91 | 2.81 | 3.8 | 24.6 | 0.0075 | 33.7 | 0.057 / 0.056 |
| M06_dof | 6.42 | 6.07 | 0.95 | 25.3 | 24.9 | 0.0398 | 17.0 | 0.040 / 0.011 |
| M06_motionblur_xform | 6.90 | 3.86 | 0.56 | 46.0 | 29.1 | 0.0933 | 12.9 | 0.090 / 0.022 |

## Reading the numbers

- Time ratios below 1 mean Cycles is faster. The two material scenes (`M04_*`) are where Cycles is clearly cheaper
  (0.25 to 0.6 of Karma's wall time and about a quarter of its CPU time). `M02_subdiv` and `M05_vdb_fire` are slower in Cycles
  (1.3 to 2.8); the rest are within about 40 % either way. Two runs of the same scene on the same machine differ by that much
  (`M02_subdiv` on 21: 1.34 in 0.5.0, 2.08 now; on 22: 1.43 and 1.27), so only the large differences mean anything.
- **Karma's volume sampling is coarse** (see testing.md): `M05_vdb_fire` takes Karma 2 to 4 s while
  Cycles needs about 6 s; the images agree (PSNR 34 dB).
- **Karma's image is not stable between runs in the two motion/DoF scenes.** The mean RGB of Karma on `M06_dof` was 0.021 in
  the first run and is 0.040 now on both Houdini versions, and on `M06_motionblur_xform` 0.049 then 0.053 (21) and 0.090 (22), while Cycles gives 0.011 and 0.022
  every time. Treat the MAE and PSNR of those two as unreliable until the cause is found (not investigated; at the
  original small resolution both scenes match Karma in their tests, so the x8 resolution may change what Karma does).
- **Image differences are mostly real differences, not noise.** `M03_sphere` (42 dB), `M04_mtlx_texture_ops` (27 dB) and
  `M05_vdb_fire` (34 dB) are close. `M01_triangle` got brighter in Cycles than in the 0.5.0 run (mean 0.043 against 0.023, Karma 0.024):
  that run let adaptive sampling stop early, this one takes all 64 samples, and the cause of the difference is not known.
  `M02_subdiv` and `M02_instancer` (Cycles brighter, 0.235 and 0.082 against 0.146 and 0.052; if a scene has no light,
  `husk`'s headlight may be rendered differently by the two, not checked) and `M04_standard_surface` (Principled BSDF is not Karma's material model) differ by
  more than sampling noise would explain.
- Sampling noise is included in MAE: at 64 samples both images are noisy, so identical renderers would not reach
  infinite PSNR.

## Sync time (1.18.0 and after)

How long the delegate takes to translate a scene, apart from rendering it: `tools/bench_sync.sh <HFS>` renders the scenes of
`tools/make_sync_bench_scenes.py` (64 x 64, 1 sample, so almost all of the time is sync) with `HD_HOU_CYCLES_SYNC_TIMING=1`,
which makes the delegate print two numbers at its first render start: `locked_sync_s`, the time prims held the Cycles scene
lock while they synced (prims cannot overlap there), and `since_creation_s`, the wall time from the creation of the delegate to
that start. Houdini 22.0.466, 12 threads, 2026-11-13, at `nice 19` on an otherwise idle machine, both builds one after the
other; two runs of each differed by under 2 %.

| Scene | What | `since_creation_s` before | after | `locked_sync_s` before | after |
|---|---|---|---|---|---|
| `many_meshes` | 20 000 cubes, each its own prim, 4 primvars and a uv map | 5.85 | 0.98 | 5.49 | 0.56 |
| `moving_meshes` | 10 000 of them with an animated transform and an open shutter | 3.14 | 0.54 | 2.91 | 0.31 |
| `many_subd` | 5 000 subdivision cubes | 1.48 | 0.25 | 1.38 | 0.14 |
| `many_curves` | 5 000 BasisCurves prims of 4 linear curves | 0.89 | 0.24 | 0.75 | 0.08 |
| `instancer` | one PointInstancer, 300 000 instances of 4 prototypes | 0.71 | 0.39 | 0.48 | 0.19 |

"Before" is 1.18.0 with the same timing print added. What changed: a geometry `Sync` reads Hydra before it takes the scene lock instead of under it (the reads
were nine tenths of the sync of a small mesh, and with the lock eleven of twelve Hydra threads waited), the primvar descriptors
of a prim are fetched once per `Sync` (`PrimvarScope`) and its topology once instead of three times. See
[architecture.md](architecture.md#threading-and-the-scene-mutex) and review-2026-11-12.md.

## Caveats

- Shared machine: other work (a desktop session and other sessions rendering and building) ran during the
  measurements; the load average was 8 to 20 at the start and end of the runs. Best of 3 and CPU time reduce the effect
  but do not remove it. Treat differences under about 30 % as noise.
- Ten small, simple scenes; no production scene, no heavy volumes, no hair, no displacement. Not a statement about
  general speed.
- Cycles' kernels are CPU AVX2 builds with Embree 3; Karma is Houdini's own build. GPU rendering (Karma XPU, Cycles
  CUDA/OptiX) was not measured: the benchmark has no device option yet.
- The script retries a failed `husk` run once (Karma crashed once at start-up on Houdini 22 in the 0.5.0 run); whether it retried this time was not recorded.
- The scenes were not authored for benchmarking; the `husk` headlight and lighting differences affect the image
  comparison more than the timings.
