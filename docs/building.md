# Building from source

Linux only. The build links the delegate against the libraries and USD headers of an installed Houdini
(`$HFS/dsolib`, `$HFS/toolkit/include`) and a Cycles 4.4.0 build in `third_party/`. One build tree per Houdini
version; the code is the same for 21 and 22. GPU kernels (CUDA, OptiX) are a separate step, see [gpu.md](gpu.md); HIP and oneAPI are not built.

## Requirements

- Houdini 21.0 (USD 0.25.5, Python 3.11) and/or Houdini 22.0 (USD 0.26.5, Python 3.13), with the HDK toolkit
  headers (`$HFS/toolkit/include`). Paths in the examples are `/opt/hfs21.0` and `/opt/hfs22.0`. Running
  `husk`/`hython` (tests) need a working Houdini install.
- CMake >= 3.20 (the project sets `cmake_minimum_required(VERSION 3.20)`), Ninja, git, bash.
- A Houdini license for `hython`: the build generates `HdHouCycles.hda` (the native Cycles shader nodes), which is
  not part of the repository. Without it the build finishes with a warning and without those nodes.
- A C++17 compiler (g++; other compilers have not been tried), curl and xz.
- OSL (on by default) needs the C++ headers of a GCC up to 15 and downloads LLVM 17 on the first build (6.5 GB
  unpacked); `export CYCLES_OSL=off` builds without it ([osl.md](osl.md)).
- GPU kernels need CUDA toolkit 13.5 (`/usr/local/cuda-13.5`, or set `CUDA_TOOLKIT`) and use `g++-15` when it exists.
- Cycles v4.4.0 source in `third_party/cycles-v4.4.0` (not in the repo; `third_party/` is git-ignored):

  ```bash
  git clone --depth 1 --branch v4.4.0 https://github.com/blender/cycles.git third_party/cycles-v4.4.0
  ```

  Do not use a newer Cycles: 4.5+ requires Embree 4, Houdini 21 ships Embree 3 (see gotchas).

## One-step build

For NVIDIA GPUs build the kernels first, because the plugin's install step copies them. Leave out the first line for
CUDA without OptiX; it must be set for both scripts.

```bash
export CYCLES_OPTIX=on
tools/build_gpu_kernels.sh /opt/hfs22.0
tools/build.sh /opt/hfs22.0
```

Without GPU kernels the plugin renders on the CPU:

```bash
tools/build.sh /opt/hfs21.0          # or /opt/hfs22.0; add --no-test to skip the M00 render test
```

`tools/build.sh <HFS> [--no-test]` does, with `TAG` = `hfs21` / `hfs22` (basename of HFS without `.0`):

1. If `build/cycles-<TAG>/build.ninja` is missing, runs `tools/configure_cycles.sh <HFS> build/cycles-<TAG>`,
   which itself creates the shim `build/shim-<basename of HFS>` with `tools/make_houdini_shim.sh` if needed.
2. Builds only the Cycles static libraries the plugin links: `cycles_session cycles_scene cycles_graph
   cycles_bvh cycles_device cycles_kernel cycles_subd cycles_integrator cycles_util extern_sky
   extern_libc_compat`.
3. Configures the plugin (`cmake -S . -B build/hou-<TAG> -G Ninja -DHOUDINI_ROOT=<HFS>
   -DCYCLES_BUILD_DIR=build/cycles-<TAG> -DCMAKE_INSTALL_PREFIX=install/<TAG>`), builds, and installs.
4. Runs `tests/run_test.sh M00_loads <HFS>` unless `--no-test`.

Use an HFS path without a trailing slash: the scripts and `CMakeLists.txt` derive names from its basename
(this is an inference from the scripts; a trailing slash has not been tried).

### Step by step

```bash
tools/make_houdini_shim.sh /opt/hfs21.0 build/shim-hfs21.0        # symlink sysroot, nothing is copied
tools/configure_cycles.sh  /opt/hfs21.0 build/cycles-hfs21        # extra args are passed to cmake
ninja -C build/cycles-hfs21 cycles_session cycles_scene cycles_graph cycles_bvh cycles_device \
      cycles_kernel cycles_subd cycles_integrator cycles_util extern_sky extern_libc_compat
cmake -S . -B build/hou-hfs21 -G Ninja -DHOUDINI_ROOT=/opt/hfs21.0 \
      -DCYCLES_BUILD_DIR=$PWD/build/cycles-hfs21 -DCMAKE_INSTALL_PREFIX=$PWD/install/hfs21
ninja -C build/hou-hfs21 && cmake --install build/hou-hfs21
```

What the helper scripts do:

- `make_houdini_shim.sh`: builds a directory of symlinks over the Houdini install so that `find_package()`
  modules written for stock library names resolve to Houdini's `*_sidefx` libraries (`libImath.so` to
  `libImath_sidefx.so`, ...). It also creates `include/OpenImageIO/pugixml.hpp` and wrapper
  `embree3/rtcore.h` / `rtcore_scene.h` headers that call `RTC_NAMESPACE_USE`.
- `configure_cycles.sh`: runs CMake on the Cycles source with `WITH_LIBS_PRECOMPILED=OFF`, the Cycles Hydra
  delegate, standalone, Blender, OSL, Alembic, pugixml, path guiding, NanoVDB, HIP and oneAPI OFF, CUDA and OptiX device code ON (`CYCLES_GPU=off` turns them off), and
  `WITH_CYCLES_USD=ON`, pointing every dependency root to the shim. It also symlinks
  `libopenvdb_sesi.so` as `libopenvdb.so` in the shim.
- `build_osl.sh`: builds OSL 1.13.12 and fetches LLVM 17 for it into `third_party/` (6.5 GB unpacked, the C++ headers of a GCC up to 15
  are needed); `configure_cycles.sh` runs it when the install is missing. `CYCLES_OSL=off` builds without OSL, see [osl.md](osl.md).
- `patch_cycles.sh`: called by `configure_cycles.sh` before CMake runs; idempotent. Replaces Cycles'
  `third_party/atomic/atomic_ops.h` (GPL-marked in 4.4.0) with `patches/cycles/atomic_ops.h`, an original
  Apache-2.0 implementation of the nine atomics Cycles uses on the host, deletes the then unreferenced
  `third_party/atomic/intern/`, and replaces the stale "GPL LICENSE BLOCK" comment in
  `third_party/sky/CMakeLists.txt` (comment only). It also applies `patches/cycles/*.patch` in name order and
  notes them in `.applied_patches` in the Cycles tree (a changed patch needs a fresh checkout). Run it by hand on an existing checkout with
  `tools/patch_cycles.sh [cycles_dir]`, then rebuild the Cycles core (the header is included everywhere).
  See [licensing.md](licensing.md).
- `CMakeLists.txt`: compile definitions that must match the Cycles build (`WITH_EMBREE`, `WITH_OPENSUBDIV`,
  `WITH_OCIO`, `WITH_OPENIMAGEDENOISE`, `WITH_OPENVDB`, `WITH_PUGIXML`, `WITH_USD`, `WITH_KERNEL_AVX2`,
  `WITH_KERNEL_SSE42`, `EMBREE_MAJOR_VERSION=3`, `CCL_NAMESPACE_BEGIN/END`); reads `PXR_MINOR_VERSION` from
  `pxr/pxr.h`; picks the first `python3.*` include directory in the toolkit; links the pxr libs from `dsolib`,
  Cycles' static libs in a `--start-group`, and Houdini's OIIO, OCIO, OIDN, Embree, OpenVDB, TBB, OpenSubdiv
  (`osdCPU`), OpenEXR/Imath, jpeg, png, tiff, zlib and zstd.

### HDK helper and MaterialX libraries

`CMakeLists.txt` also builds `hdHouCyclesGeo.so` (`src/hdk/houVolume.cpp`, target `hdHouCyclesGeo`): the HDK headers need Houdini's own compile
flags (C++ standard, defines), which the delegate does not use, so CMake takes them from `hcustom -c` of the Houdini in `HOUDINI_ROOT` (the
module is skipped when that fails) and the delegate loads the module with `dlopen` from its own directory when a `HoudiniFieldAsset` points to a
`.bgeo` file. The delegate also links `libMaterialXCore` and `libMaterialXFormat` of that Houdini (`mtlxGraph.cpp`) and reads
`$HFS/houdini/materialx/libraries` at run time; without `$HFS` node graph expansion is off.

### Result

`install/<TAG>/houdini/` contains:

```
dso/usd_plugins/hdHouCycles.so
dso/usd_plugins/plugInfo.json                  # root file listing */resources/
dso/usd_plugins/hdHouCycles/resources/plugInfo.json
UsdRenderers.json                              # registers HdHouCyclesPlugin as "Cycles"
packages/Hou_CyclesDelegate.json               # Houdini package, sets HOUDINI_PATH
```

The package file contains the absolute install prefix chosen at configure time, so an install tree is not
relocatable.

## Compiler flags

The Cycles core and the delegate are built with `-O3 -march=x86-64-v3 -mtune=native` (`HOU_CYCLES_CPU_FLAGS`): AVX2, BMI2 and
FMA for the host code, which every x86 CPU since 2013 has, with the instruction scheduling tuned for the build machine. So the
RPMs built here run on other machines too. For a build that only has to run on the machine that compiles it:

```bash
HOU_CYCLES_CPU_FLAGS="-O3 -march=native" tools/build.sh /opt/hfs22.0
```

(`tools/configure_cycles.sh` reads the variable for the core and `tools/build.sh` hands it to the plugin's CMake, so one variable
covers both; changing it rebuilds everything.) Cycles' hot CPU kernels are not affected: they
are compiled once per instruction set (SSE2, SSE4.2, AVX, AVX2) and the best one for the CPU is chosen when the render starts. The GPU
kernels are built by nvcc for the architectures in `CYCLES_CUDA_ARCHS` with `--use_fast_math` as Cycles does.

## Using the install

For `husk` (what the tests do):

```bash
cd /opt/hfs21.0 && source ./houdini_setup && cd - >/dev/null
export LD_LIBRARY_PATH=/opt/hfs21.0/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export HOUDINI_PATH="$PWD/install/hfs21/houdini;&"
husk --renderer HdHouCyclesPlugin -o out.exr scene.usda
```

For the Houdini GUI: `export HOUDINI_PACKAGE_DIR=$PWD/install/hfs21/houdini/packages` before launching
`houdini` (the package file sets `HOUDINI_PATH`), or copy/link the package file into `$HFS/packages`.

## RPM

`tools/make_rpm.sh <21|22>` builds a binary RPM from an existing `install/hfs<N>` tree with
`packaging/hou-cycles-delegate.spec` and writes it to `dist/` (git-ignored). It needs `rpmbuild`. Package name
`hou-cycles-delegate-houdini<N>`; the version is the first line of the `VERSION` file (override with
`PKG_VERSION`). The same file feeds CMake (`HOU_CYCLES_DELEGATE_VERSION` in the Houdini package) and the release
job of the CI workflow, which refuses a tag that is not `v` + `VERSION`.

Package contents (checked with `rpm -qpl`, identical for 21 and 22 apart from the number): everything under
`/opt/hou_cycles_delegate/<N>/` -- `houdini/dso/usd_plugins/` (the plugin, its `plugInfo.json`s),
`houdini/UsdRenderers.json`, `houdini/soho/parameters/HdHouCyclesPlugin_*.ds`, `licenses/` (Apache-2.0 text, `NOTICE`, third-party notices) and
`packages/hou_cycles_delegate.json`. The package has no dependencies (`AutoReqProv: no`; it needs Houdini at
`/opt/hfs<N>.0`), and it does not own anything under `/opt/hfs<N>.0`.

`tools/test_rpm.sh <21|22>` checks a built package without installing it: it extracts the RPM into a scratch directory
(`rpm2cpio`), checks the file list and the package file, runs `ldd` on the plugins against Houdini's `dsolib`, runs the
scriptlets against a scratch Houdini directory, checks the Render Settings UI with `hython` and renders `M00_loads` with `husk`, using only the
extracted tree. It passed on Houdini 21 and 22 for the 1.8.0 packages. `rpm -i` itself needs root and was not run.

Scriptlet behaviour (what `tools/test_rpm.sh` runs):

- `%post` links `/opt/hfs<N>.0/packages/hou_cycles_delegate.json` to the packaged file when that `packages`
  directory exists, otherwise prints the `HOUDINI_PACKAGE_DIR` to use. It runs on install and upgrade.
- `%preun` removes the link only on full removal (`$1 = 0`), and only when it is a symlink pointing at this package, so
  an upgrade keeps the link and a file or link of someone else with the same name is left alone.
- Installing Houdini after the RPM leaves no link: set `HOUDINI_PACKAGE_DIR` or reinstall the RPM.
- `rpmlint` was not available when this was written, so the spec has not been linted.

## Gotchas

Collected from the internal plan, build scripts and code comments.

### Toolchain and dependencies

- **Embree**: Houdini's Embree 3 lives in a namespace (`embree_3_13_1_sidefx`) and in one shared library,
  `libembree_sidefx.so`. The shim's wrapper headers add `RTC_NAMESPACE_USE`. Cycles >= 4.5 (Blender 4.5+) needs
  Embree 4, which does not compile against Houdini 21; hence Cycles 4.4.0. The alternative would be a private
  static Embree 4 with hidden symbols (not done).
- **pugixml**: OIIO's bundled copy is under `OpenImageIO/detail/pugixml/`; Cycles looks for
  `OpenImageIO/pugixml.hpp`. The shim symlinks it.
- **OpenJPEG / Epoxy**: Cycles' CMake requires an OpenJPEG library and Epoxy even though the core does not
  use them. `configure_cycles.sh` passes `libz.so` as a dummy `OPENJPEG_LIBRARY`. The official `cycles_hydra`
  delegate is not built (it needs Epoxy).
- **NanoVDB / TBB**: NanoVDB is disabled. With `NANOVDB_USE_TBB` the link can fail with oneAPI TBB (reported
  upstream for Blender 5.0, fixed by OpenVDB 13 which comes with Houdini 22).
- **Prebuilt libraries**: Cycles prefers Blender's precompiled libraries; keep `WITH_LIBS_PRECOMPILED=OFF`.
- **Symbol conflicts**: the plugin links with `-Wl,--exclude-libs,ALL -Wl,-Bsymbolic` and hidden visibility so
  its static Cycles code does not clash with Houdini's own OIIO/TBB. It also uses `-Wl,--disable-new-dtags` so
  the `RPATH` (not `RUNPATH`) is inherited by transitive dependencies such as OIDN core. The RPATH is
  `$HFS/dsolib` because not every pxr library (for example `hgi`) is already loaded by `husk`/`hython`.
- **OIDN at run time**: Houdini's libOpenImageDenoise has a bogus RUNPATH, so `LD_LIBRARY_PATH` must include
  `$HFS/dsolib` (`run_test.sh` does it).
- **Compile definitions must match** between the Cycles build and the plugin, because they change struct
  layouts. Change one, change both.
- **USD 0.26 (Houdini 22)**: `HdRendererPlugin::IsSupported` changed signature
  (`HdRendererCreateArgs const &, std::string *`); `plugin.cpp` uses `#if PXR_VERSION >= 2600`. Python
  headers are detected by globbing `python3.*` (3.11 in H21, 3.13 in H22).
- **Houdini plugin discovery**: Houdini does not install a root `plugInfo.json` in `dso/usd_plugins/`, so one is
  shipped (`"Includes": ["*/resources/"]`); the plugin's `LibraryPath` is relative to `Root`.
- **Stock hdcycles reference**: `third_party/hdcycles-boberfly` exists only as a code reference and is not
  built.

### Cycles API and code

- **Include order**: `scene/shader.h` must precede `scene/background.h`, or `Background::set_shader()` resolves
  to the `bool` overload (comment in `session.cpp`).
- **`ShaderNode::input("Base Color")` looks up by UI name; `type->find_input` uses the internal name**
  (`base_color`). `material.cpp` uses the UI names.
- **Principled BSDF** needs `Specular IOR Level` set to 0.5 explicitly to match UsdPreviewSurface.
- **`VtValue::Get<T>()` with the wrong type returns an empty value silently**. Instance rotations arrive as
  `VtQuathArray`, not `VtVec4fArray`, so the instancer checks all three types.
- **Subdivision default**: a USD mesh without `subdivisionScheme` is `catmullClark`, so it goes through the
  subdivision path (and Cycles dicing).
- **Hair shape**: `SceneParams::hair_shape = CURVE_THICK` must be set when the session is created.
- **Session sample cap**: the default `sample_subset_length` (1024) caps the achievable samples; the delegate
  sets it to `Integrator::MAX_SAMPLES`.
- **`Session::start()` on a finished session** re-launches the thread and zeroes the sample counter; see
  architecture, convergence.
- **`HdRenderBuffer` / Linux without GL interop**: Allocate only sets the size and Map must allocate (upstream
  bug fixed by patch D16272 in Blender's Hydra delegate); this delegate allocates in `Allocate` and the output
  driver always copies into the CPU buffer.

### GPU

CUDA 13.5 compiles the Cycles 4.4 kernels on glibc 2.43 with g++-15; earlier toolkits clash with glibc over `rsqrt`. Steps, versions and the
OptiX headers are in [gpu.md](gpu.md).
