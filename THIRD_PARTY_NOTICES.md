# Third-party notices

Hou_CyclesDelegate is licensed under the Apache License 2.0 (`LICENSE`, `NOTICE`). This file lists
what else ends up in a built package, so that anyone redistributing it (for example together with
Houdini) can carry the right notices. It was compiled from the licence headers of the sources
and from the link lines of the build; it is **not legal advice** and should be checked by whoever
redistributes the binaries.

## Compiled into `hdHouCycles.so` (static)

| Component | Where | License | Copyright |
|---|---|---|---|
| Cycles 4.4.0 (`libcycles_*`) | `third_party/cycles-v4.4.0` (not in this repository; fetched at build time) | Apache-2.0 | Blender Foundation and Cycles contributors |
| Hosek-Wilkie sky model | Cycles `third_party/sky` (`sky_model.cpp`) | BSD-3-Clause | 2012-2013 Lukas Hosek, Alexander Wilkie |
| Nishita sky model | Cycles `third_party/sky` (`sky_nishita.cpp`) | Apache-2.0 | 2011-2020 Blender Foundation |
| Atomic operations | `patches/cycles/atomic_ops.h` (replaces Cycles `third_party/atomic`, which was jemalloc derived) | Apache-2.0 (original code of this project) | Hou_CyclesDelegate contributors |
| MikkTSpace | Cycles `third_party/mikktspace` (only if linked; the delegate currently computes its own tangents) | Apache-2.0 (per its header) | 2011 Morten S. Mikkelsen, 2022 Blender Foundation |
| Open Shading Language 1.13.12 (`liboslexec`, `liboslcomp`, `liboslquery`, `liboslnoise`; its `stdosl.h` and shader headers in `cycles/shader/`) | `third_party/osl-src-1.13.12` (not in this repository; fetched at build time by `tools/build_osl.sh`) | BSD-3-Clause | Contributors to the Open Shading Language project |
| LLVM and Clang 17.0.6 (static libraries, inside OSL's JIT and compiler) | `third_party/llvm-17.0.6` (not in this repository; fetched at build time by `tools/build_osl.sh`) | Apache-2.0 WITH LLVM-exception | The LLVM Project contributors |
| Hex-tiling algorithm (`kma_color_hextiling`, `kma_normalmap_hextiling`, `kma_hextiled_triplanar_color` in `src/delegate/material.cpp`) | the algorithm of Morten S. Mikkelsen's "Practical Real-Time Hex-Tiling" (hextile-demo), written again as Cycles nodes; no source of it is copied | MIT (the algorithm and the demo it comes from) | 2022 mmikk |
| `extern_libc_compat`, `cuew`, `hipew` | Cycles `third_party/` | Apache-2.0 / as in each directory's `LICENSE` | see the files |

| OptiX 8.0 SDK headers (function table and stubs), **only in a build with `CYCLES_OPTIX=on`; the published RPMs include it** | `third_party/optix-dev-8.0.0` (not in this repository; fetched at build time by `tools/fetch_optix_headers.sh`) | NVIDIA Software Developer Kits, Samples and Tools License Agreement (not open source), see [docs/licensing.md](docs/licensing.md) | NVIDIA Corporation |

GPU kernels in `cycles/lib/` are compiled from Cycles' sources (Apache-2.0) with NVIDIA's CUDA toolkit, whose compiler may add its own support code to them. At run time they use the CUDA library (and in a build with it OptiX's) of the user's NVIDIA driver, which are not redistributed.

The full texts shipped by Cycles are in `third_party/cycles-v4.4.0/src/doc/license/`
(Apache-2.0, BSD-3-Clause, MIT, Zlib) and are installed with the package in
`/opt/hou_cycles_delegate/<N>/licenses/`.

**Licensing note (resolved).** Two Cycles 4.4.0 files that are compiled into `hdHouCycles.so` carried
GPL-2.0-or-later comments: the atomics header (`third_party/atomic/atomic_ops.h` and `intern/*.h`, a stale
"GPL LICENSE BLOCK") and the Nishita sky model's vector helper (`third_party/sky/source/sky_float3.h`). The build
replaces both with original Apache-2.0 code, [`patches/cycles/atomic_ops.h`](patches/cycles/atomic_ops.h) and
[`patches/cycles/sky_float3.h`](patches/cycles/sky_float3.h), installed by `tools/patch_cycles.sh` (called from
`tools/configure_cycles.sh`), which also replaces the GPL comment in the build script `third_party/sky/CMakeLists.txt`.
The sky output with the replacement is bit-identical to the original (162 parameter combinations compared).
After patching, `grep -rIl "GNU General Public License"` over the Cycles `src/` and `third_party/` trees finds
only `src/tools/sync_blender_commits.py`, a maintenance script that is neither compiled nor shipped. See
[docs/licensing.md](docs/licensing.md).

## Linked dynamically (shipped with Houdini, not redistributed by this package)

Resolved from `$HFS/dsolib` at run time (`ldd hdHouCycles.so`): USD (`libpxr_*`), OpenVDB
(`libopenvdb_sesi`), OpenSubdiv (`libosdCPU`), OpenImageIO, OpenColorIO, OpenEXR/Imath, Embree,
OpenImageDenoise, oneTBB, Boost, Blosc, libpng, libjpeg, libtiff, zlib, zstd, ICU, freetype, Python 3, MaterialX (with its OSL generator).
These are SideFX's builds under their own licences (for example OpenVDB is MPL-2.0, USD is a
modified Apache-2.0, OpenSubdiv a modified Apache-2.0). Building the plugin also uses Houdini's
headers (HDK / `toolkit`), whose terms are set by SideFX.

## Not part of the package

- `third_party/hdcycles-boberfly` (Apache-2.0): cloned only as a reading reference; no source from it
  is included in this repository.
- The comparison images in `docs/comparison/` contain renders made with Karma (SideFX) of this
  project's own test scenes; they are documentation and are not installed by the RPMs.
