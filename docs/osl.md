# OSL and the fallback for nodes without a translation

The delegate can shade with **Open Shading Language**, with `cycles:shading_system` set to `osl` (Render Settings, Device folder; default `svm`). It adds two things native Cycles nodes cannot do: shaders written in OSL, and the MaterialX definitions with no Cycles counterpart that MaterialX can generate as OSL. With the default `svm` nothing changes: every material is a Cycles node graph built by `src/delegate/material.cpp`.

**CPU only.** This OSL is built without OptiX, so `cycles:shading_system osl` with a GPU device renders on the CPU, with a warning on stderr. `CYCLES_SHADING_SYSTEM` in the environment overrides the setting, as `CYCLES_DEVICE` does for the device. The core and the plugin need a build with OSL, the default; `CYCLES_OSL=off tools/build.sh` leaves it out, and then `osl` warns and uses SVM.

## Shaders written in OSL

```usda
def Shader "shader"
{
    uniform token info:implementationSource = "sourceAsset"
    uniform asset info:osl:sourceAsset = @./glow.osl@      # .osl or .oso; or sourceCode with info:osl:sourceCode
    color3f inputs:tint = (0.1, 0.3, 0.5)
    token outputs:surface
}
```

- `.osl` and inline code are compiled when the material syncs, with `stdcycles.h` as the standard header and the shader's directory on the include path. Nothing is written beside the source. `.oso` files have to come from OSL 1.13; Houdini ships no `oslc`, and `third_party/osl-1.13.12-<TAG>/bin/oslc` is the one the build makes.
- Each shader parameter is a socket with the name of the USD input: float, int, string, colour, vector, point, normal, closure. Connections work both ways with native nodes.
- A struct parameter (`vector2`, `color4`) has a socket per field in Cycles (`uv.x`, `c.rgb`, `c.a`); the delegate fills them from the one USD input. A native colour has no alpha to give: it reads as 1, unless it is a constant, or an image (the code reads its alpha; no scene checks that one).
- **A surface that only writes `Ci` works**, as USD shaders usually are. Cycles only reads closure outputs, so the delegate rewrites the `.oso` text to add an output with the value of `Ci`, also for a shader that leaves with `exit()`. Other outputs are not touched.
- A terminal asks for `surface` or `out` whatever the shader calls its output: that means its first closure output.
- **`phong(normal N, float exponent, float cosine)`** is a closure of this build (core patch 0020, `stdcycles.h`), what the Phong BSDF node (`cycles:phong_bsdf`) uses under OSL. It takes one argument more than the `phong(N, exponent)` of the OSL specification: `cosine` 1 is that Phong lobe, 0 leaves out the cosine of the light (Karma's gloss). Checked with the OSL variant of `M04_native_phong`. Cycles' own `phong_ramp` was already there.

### OSL on the GPU and in the Solaris viewport

- **Viewport (checked):** `CYCLES_SHADING_SYSTEM=osl tests/run_viewport_test.sh` on Houdini 21 (headless weston, Cycles CPU): the 12 checks pass, the image refines, restarts on a camera move and converges, with no fallback warning. It checks that the viewport works with the OSL shading system, not an OSL shader written in a LOP network (no such scene exists). Houdini 22: pending.
- **GPU (not built, measured what it needs):** Cycles 4.4 has the OptiX OSL path in its source (`device/optix/device_impl.cpp`, the kernels `kernel_optix_osl` and `kernel_optix_osl_services`, built by `src/kernel/CMakeLists.txt` when `WITH_CYCLES_OSL` and OptiX are both on). It needs an OSL built with `OSL_USE_OPTIX=ON` (OSL 1.13.12's CMake has the option; this project's OSL is built with it off), OptiX headers (`third_party/optix-dev-8.0.0` is there), the CUDA toolkit (there), and an LLVM with the NVPTX target (the LLVM 17.0.6 of `tools/build_osl.sh` has it, `llvm-config --targets-built`). So the pieces exist; what is missing is a second OSL build and a rebuild of the OptiX kernels with OSL, and a way to see it work (`M04_osl_*` on `CYCLES_DEVICE=optix`). It was not attempted in this session (kernels were rebuilt once for patch 0024). OSL stays CPU-only, with the warning.

### What does not work

- **`getattribute` of a primvar returns nothing on its own.** Cycles only exports attributes that a node of the shader asks for, and it does not look inside a script (`getattribute("st", p)` and `getattribute("geom:uv", p)` were both not found). Feed it in: a `UsdPrimvarReader` or `ND_geompropvalue` connected to an input of the shader.
- `texture()` in a shader reads the file as it is: no colour space conversion, whatever the file is. It goes through OIIO, not Cycles' image manager.
- Displacement shaders that write `P` or `N` are not wired: only closure outputs and `Ci` are, plus any output connected by hand to a displacement node.
- `outputs:osl:surface` is not read: the delegate's render contexts are `cycles`, `kma`, `mtlx` and the universal one. Use `outputs:surface`.
- **`Dx` and `Dy` are not the screen's x and y.** Cycles keeps one width per ray, and builds both from it along a frame it picks in the surface (`differential_from_compact`, `make_orthonormals` of the normal): diagonal on a quad facing the camera. A shader that takes a direction from them leans the wrong way. Houdini 21's `heighttonormal` is one: `(-Dx(in), Dy(in))` gave `(-0.196, 0.196)` for a height that only changes along u, where the right normal has no y. Houdini 22's builds its frame from the derivatives of the UVs too, and is right.
- Not tried: OSL on a volume terminal, a light's shader, and OSL shaders in the Solaris GUI.

## MaterialX nodes through MaterialXGenOsl

With `cycles:shading_system osl`, a `ND_*` definition with no native translation and no node graph goes to `libMaterialXGenOsl` (shipped with Houdini), and the generated code is compiled into one OSL node in the graph. Everything the native path covers stays native. With `svm` these nodes stay unmapped as before.

Of the 96 definitions unmapped natively, tried one by one on Houdini 22:

| Definitions | Result |
|---|---|
| `over`, `disjointover`, `in`, `out`, `mask`, `matte`, `premult`, `unpremult` (`color4`) | **Work**, against the formula of each definition (`M04_osl_mtlx`). The alpha travels between OSL nodes and from a constant, and is lost through a native node. Marked *osl* in [mtlx_coverage.md](mtlx_coverage.md). |
| `heighttonormal` | **Houdini 22 only.** Works as defined there, against an analytic ramp (`M04_osl_mtlx`); Houdini 21 has an older definition, left untranslated with the usual warning (black), see below. Karma's result was about 9 times stronger on a noise height (std 0.097 against 0.011), so this is the definition, not Karma. |
| `flake2d`, `flake3d`, `hextilednormalmap` (Houdini 22; not in 21's libraries) | **Work**, statistics near Karma 22's (`M04_osl_mtlx_22`). Random patterns: not the same flakes. |
| `hextiledimage` (Houdini 22) | **Renders, does not match Karma.** `texture()` does not convert colour spaces, so an sRGB file comes out unconverted. On a linear EXR, over one test quad, the means differ too: (0.57, 0.40, 0.23) against Karma's (0.38, 0.41, 0.38); with few random tiles that may not mean much, and it was not looked into. Still *no* in [mtlx_coverage.md](mtlx_coverage.md). |
| matrices (`creatematrix`, `determinant`, `invertmatrix`, `transpose`, maths and conditionals on them), arrays (`arrayappend`), string outputs | **No:** Cycles has no OSL socket for them, and arrays have no OSL implementation. The delegate does not try. |
| `time`, `frame` | **No,** excluded on purpose: they ask `getattribute`, Cycles' OSL has neither, and the result is a wrong constant. |
| `curveadjust`, `conical_edf`, `measured_edf`, `thin_film_bsdf`, `thin_surface`, `mix_displacementshader` | **No:** MaterialX has no OSL implementation of them. |
| `generalized_schlick_edf`, `dot_lightshader` | **No:** the generated code does not compile (`null_closure`). |
| lights (`directional_light`, `point_light`, `spot_light`) | **No:** not nodes a material uses; no definition in the libraries. |
| `geompropvalue_integer`, `geompropvalue_boolean`, `add_integer`, `subtract_integer`, `ifgreater_boolean` and the like | Generate and compile, **not checked** by a scene. |

`kma_*` nodes are not MaterialX and do not go this way: the 35 unmapped ones stay unmapped.

## What happens to a node the delegate cannot translate

- A node type that is not matched in `GraphBuilder::create` (an OSL-implemented node, a VEX or `sourceCode` shader, an
  `ND_*` / `kma_*` node listed as *no* in [mtlx_coverage.md](mtlx_coverage.md)) is reported once per type with
  `TF_WARN "Unsupported material node type '<id>' (using defaults)"` and produces no output.
- Whatever it feeds uses the default of that input: the authored value of the input if there is one, else the node
  definition's default (0.8 for the base colour of `standard_surface`, 0 inside a multiply, no normal perturbation, ...).
  The rest of the graph is built as usual.
- A surface terminal that cannot be built at all (an unknown shader as the surface, or a surface whose node is not
  translated) gives the default surface of the delegate (`cycles:match_karma_default_shader` on: Karma's, a diffuse of 0.4 x the
  `displayColor` of the geometry, white without one, plus a faint Phong gloss; off: a plain diffuse of it, 0.8 grey without one). The delegate adds `TF_WARN "Material <path>: no surface the delegate can translate, using the default
  surface"` for the material.
- The render never fails because of a material. `M04_osl_fallback` covers an unknown node feeding a colour, inside a
  maths node, and an unknown surface, next to a graph that is translated.
- husk does not print the `TF_WARN` of a delegate (see lessons.md), so the warnings are not asserted by a test;
  they appear in sessions that print USD diagnostics (a hython `UsdImagingGL` session; the Solaris console was not looked at).

These fallbacks are also what an OSL shader gets with `svm` (with `hdHouCycles: warning: OSL shader ... needs cycles:shading_system osl` on stderr, which husk shows) and a shader that is missing or does not compile (OSL's error, then the same warning). `M04_osl_source` covers them.

## What can be done without OSL

Most of what the OSL layer of the original plan was for is now translated directly: the MaterialX nodes that have a
Cycles equivalent (about 690 of 900 definitions, see [mtlx_coverage.md](mtlx_coverage.md)), the Karma nodes with an
equivalent, Lama. What is left without OSL are nodes with no Cycles node to map to: definitions that have no node graph and no Cycles counterpart (`flake2d/3d`, `hextiledimage`, `blur`, `heighttonormal`, `curveadjust`,
`thin_film`, array and matrix nodes), and anything written in VEX or OSL by the user.
The MaterialX definitions that **are** node graphs in Houdini's libraries (`circle`, `grid`, `hexagon`, `tiledcircles`,
`colorcorrect`, the colour space transforms, `unifiednoise`, ... about 80) are now translated by expanding that graph into
the nodes that are mapped (`mtlxGraph.cpp`, `GraphBuilder::expandNodeGraph`, [mtlx_coverage.md](mtlx_coverage.md) status
*graph*), which is cheaper than OSL. glTF PBR and Disney go to Principled BSDF.

## Why OSL has to be built from source (checked 2026-11-09)

The obstacle is not in Cycles but in getting an OSL that can live in Houdini's process.

- **Houdini does not ship it.** `$HFS/dsolib/libHOSL.so` has only `OSLQuery` (49 exported OSL symbols, namespace `HOSL_v1_13`); `ShadingSystem` is not exported and there are no OSL headers in `$HFS/toolkit/include`. Karma keeps its OSL to itself.
- **Fedora's `openshadinglanguage-libs` 1.15.4 cannot be used.** It is built against the system's OpenImageIO 3.1, and OSL's API passes OIIO types (`ustring`, `TextureSystem`) across. The delegate is built against Houdini's OIIO 2.5 (namespace `HOIIO_v2_5`). Its headers (`openshadinglanguage-devel`) are not installed either.
- **A system LLVM may not do.** One with only `llvm-libs` 22 without headers, and OSL 1.13 accepts LLVM up to 19.

## Building OSL against Houdini

```bash
tools/build_osl.sh /opt/hfs21.0      # result in third_party/osl-1.13.12-hfs21, about 2 minutes with 6 jobs
tools/build_osl.sh /opt/hfs22.0      # result in third_party/osl-1.13.12-hfs22
```

The script fetches `clang+llvm-17.0.6-x86_64-linux-gnu-ubuntu-22.04.tar.xz` (998 MB, 6.5 GB unpacked in `third_party/llvm-17.0.6`, not the 5 GB first estimated) and the OSL v1.13.12.0 source, the version Houdini's `libHOSL` comes from, into `third_party/` if they are missing. Each install is 65 MB: static `oslcomp`, `oslexec`, `oslquery`, `oslnoise`, the headers, `oslc`, `oslinfo` and the standard shaders. One install per Houdini version, because the two ship different OpenEXR versions (21 has 3.3.2, 22 has 3.4.3) although both have OIIO 2.5.18.

What the script has to work around, none of it needing a patch to OSL:

- **No config files.** Houdini ships no CMake packages for OIIO, Imath, OpenEXR or pugixml, so the script writes minimal ones in `build/osl-deps-<TAG>`. They are interface targets because OSL's `FindOpenEXR.cmake` reads the libraries from `INTERFACE_LINK_LIBRARIES`.
- **No Boost.** OSL only needs `flat_map`, `flat_set`, `thread_specific_ptr` and `hash`. Forwarding headers map them to Houdini's `hboost` (`namespace boost = hboost`), with `BOOST_CUSTOM=ON`.
- **No pugixml.** OSL includes `pugixml.hpp` in one file. The forwarding header uses the copy inside OIIO, which is header only and declares the `pugi` alias itself.
- **Clang 17 cannot parse the libstdc++ of GCC 16** when it compiles the shadeops to bitcode (`__normal_iterator` is incomplete in `stl_iterator.h`). Clang's bitcode has to come from LLVM 17 for LLVM 17 to read it, so the system's clang 22 is not an option. libc++ from the LLVM archive compiles, but it mangles `ustring::make_unique` with `std::__1`, which Houdini's OIIO does not export. So a wrapper passes `--gcc-install-dir` for the newest GCC up to 15 (this machine has the headers of GCC 15) and `-include cstdint`, which OSL's `platform.h` is missing. **A machine with only GCC 16 headers cannot build this**, and the script stops with that message. The rest of OSL is compiled by the usual g++ 16.
- **`-ltinfo`.** `llvm-config` asks for it, for coloured terminal messages, and some systems have no `libtinfo.so` link. The script installs a hidden stub `libtinfo.a` that says there is no terminal, which also spares the plugin a runtime dependency on ncurses. The real library's functions are not replaced for anyone else in the process.
- **Link order.** `liboslexec.a` needs symbols of `liboslcomp.a`, so a static link needs them in a `--start-group` (the plugin does that already). OSL's own `testshade` does not link statically for this reason, and is off in the script.

### What was verified

- `oslc` compiles a shader against the installed `stdosl.h`, and `oslinfo` reads it, on both versions.
- OSL's `testshade`, relinked by hand with the group above, gives the analytic result of a test shader (`color(0.5, 4, 1)`, built from a parameter, `sqrt` and `cos`, with `noise` in range), on both versions. So the JIT and the embedded bitcode work.
- The same result from a throwaway shared library **linked like the plugin** (`-Wl,--exclude-libs,ALL -Wl,-Bsymbolic`, all of OSL and LLVM static, one exported function) and loaded with `RTLD_LOCAL`, which was the main worry: OSL finds its shadeops through its own table (`InstallLazyFunctionCreator`), not through `dlsym`, so hiding them is fine. It also runs inside `hython` 21 and 22 next to Houdini's `libHOSL.so` loaded `RTLD_GLOBAL`.
- That library depends on nothing outside Houdini and the C/C++ runtime: no `libtinfo`, no `libxml2` (only LLVM's Windows manifest code uses it, and it is not linked in).

## Native materials with OSL on

Every `M04_*` and `M05_*` scene written for SVM was rendered with `CYCLES_SHADING_SYSTEM=osl` on Houdini 21 and its own check run: 52 of 53 pass, so the native translation also holds under OSL, closures and volumes included. The one that fails is `M04_mtlx_texture_ops`: a 2x2 image read at a texel's centre gives (0.94, 0.03, 0.03) against (0.84, 0.006, 0.0025) with SVM. The filter of an image node seems to differ on so small a texture; not investigated. The rest of the suite (AOVs, lights, GPU) was not run in this mode, and these scenes are not run this way by `tests/run_all.sh`.

**AOVs** (AOV Output nodes, the `aov:` inputs of Karma AOV 2.0) are written in OSL too since core patch 0017: Cycles had no OSL code for them. Each one is a layer `node_output_aov` whose outputs are the group's renderer outputs (so OSL never skips it); the kernel reads them after the group ran and writes them with the same weights as SVM (composited by opacity). `M07_karma_aov_surface_osl` renders `M07_karma_aov_surface` this way.

## How it is built into the plugin

- `tools/configure_cycles.sh` has `CYCLES_OSL` (default `on`): `WITH_CYCLES_OSL=ON` with the install of `tools/build_osl.sh`, built first if it is not there. No Cycles patch was needed.
- `CMakeLists.txt` reads that from the core's cache and defines `WITH_OSL`, which has to match. OSL, LLVM and clang are static inside the plugin's `--start-group`, private to it through `--exclude-libs,ALL`. `cycles/shader` in the plugin has Cycles' compiled node shaders and the OSL headers (120 files, 3.8 MB).
- The GPU kernels are the same: they are built without `WITH_OSL`.

**Size, measured:** the plugin grows from 16 MB to 177 MB (154 MB stripped), the RPM from 22 MB to 56 MB. All LLVM targets and clang's front end are in there; no attempt was made to reduce it.

**A bug that only OSL shows:** Cycles' node shaders test `attribute == ""`, which is false for an unset string socket (`ustring()` is not `ustring("")`), so a UV map node with no name read nothing. Blender always sets these sockets. The delegate sets every unset string socket to `""` when the scene shades with OSL.
