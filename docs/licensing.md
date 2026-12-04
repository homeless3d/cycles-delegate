# Licensing

**Goal:** SideFX (or anyone) can use, modify and redistribute this plugin, including inside a Houdini
distribution, without negotiating anything with the author.

**Decision:** the project stays under the **Apache License 2.0** (`LICENSE`). It is the licence that
fits this goal best: permissive (no copyleft obligations on whoever ships it), explicit patent grant
and patent-retaliation clause (what a company's lawyers look for), the same licence as Cycles (the
engine compiled into the plugin) and compatible with USD's and OpenSubdiv's modified Apache-2.0.
Nothing was relicensed, because nothing needed to be: Apache-2.0 already allows commercial use,
modification, sublicensing of derivative works and binary redistribution, provided the licence text,
`NOTICE` and the third-party notices travel with the binaries.

## What was added to make redistribution straightforward

- `NOTICE` (Apache section 4(d)): copyright line and pointers. The copyright holder is written as
  "The Hou_CyclesDelegate authors"; put a legal name there if you want one on record.
- `THIRD_PARTY_NOTICES.md` and `licenses/THIRD_PARTY_LICENSE_TEXTS.txt`: what is statically compiled in
  (Cycles and its bundled BSD / Apache code), what is only linked dynamically from Houdini, and what is
  not shipped. Both files, plus `LICENSE` and `NOTICE`, are installed by the RPMs in
  `/opt/hou_cycles_delegate/<N>/licenses/`. The RPM `License:` field lists the SPDX expression.
- `CONTRIBUTING.md`: contributions come in under Apache-2.0 (section 5), commits carry a DCO sign-off,
  no copyleft or proprietary code is accepted.
- `tools/add_spdx.py`: adds `SPDX-License-Identifier: Apache-2.0` and the copyright line to source
  files (`--check` lists files without it). It is idempotent; run it once the branches that edit
  `src/` are merged, to avoid conflicts.

## What the repository does not contain

No code from Karma, from Houdini's HDK samples or from the reference project `hdcycles` is copied here
(`third_party/` is git-ignored and is only a build-time checkout of Cycles and a reading reference).
Houdini's headers and libraries are used to build and link; the terms of the HDK are SideFX's own, so
SideFX does not need our permission for that part, and others building the plugin need a Houdini
installation under their own licence.

## Resolved: GPL-marked atomics header in Cycles

Cycles 4.4.0 ships `third_party/atomic/atomic_ops.h` (+ `intern/*.h`, Blender's adaptation of the
jemalloc atomics) with a stale "GPL LICENSE BLOCK" header, and it is compiled into the plugin through
`src/util/atomic.h`. This project no longer uses that code: `tools/patch_cycles.sh` (called by
`tools/configure_cycles.sh`) replaces the header with `patches/cycles/atomic_ops.h`, an original
Apache-2.0 implementation on the GCC/Clang `__atomic` builtins, and deletes `intern/`. It implements
only the nine functions the host code of Cycles 4.4.0 calls: `atomic_add_and_fetch_z`,
`atomic_sub_and_fetch_z`, `atomic_fetch_and_update_max_z`, `atomic_add_and_fetch_u`,
`atomic_fetch_and_add_uint32`, `atomic_fetch_and_sub_uint32`, `atomic_fetch_and_or_uint32`,
`atomic_cas_float`, `atomic_add_and_fetch_fl`. The same script replaces the stale GPL comment in the build
script `third_party/sky/CMakeLists.txt` (comment only; the file is not compiled code).

Verification (Houdini 21 and 22): the Cycles core and plugin were rebuilt from scratch against the
patched tree; the full suite (81 scenes plus the live-edit scenarios) passes; a 64 sample render is
bit-identical with 1 and 12 threads and identical to the build with the original header.

What was found afterwards, and fixed the same way: `third_party/sky/source/sky_float3.h` (the vector helper of the
Nishita sky model, compiled into the plugin) also carried a GPL-2.0-or-later comment. `patches/cycles/sky_float3.h`
is an original replacement written from how the sky model uses the type, installed by `tools/patch_cycles.sh`.
Check: the sky model compiled with the original and the replacement header produces bit-identical output for 162
combinations of sun elevation, altitude, air, dust and ozone density (texture and sun values), and the plugin was
rebuilt on Houdini 21 and 22 against the patched tree.

What remains, honestly:

- `src/tools/sync_blender_commits.py` in the Cycles tree is GPL-2.0-or-later; it is a maintenance script, not
  compiled or shipped.
- The first check of this issue grepped only for the literal text "GPL LICENSE BLOCK" and missed the sky helper,
  whose comment is worded differently. The check that counts is a search for "GNU General Public License" and
  "GPL" over the whole Cycles tree after patching; run it again when Cycles is upgraded.
- The patches apply to a git-ignored checkout; anyone building without `configure_cycles.sh` (for example by
  running CMake on Cycles by hand) must run `tools/patch_cycles.sh` first.

## Not legal advice

This is a technical inventory done by reading licence headers and link lines. Whoever redistributes
the binaries should have it reviewed.

## NVIDIA OptiX and CUDA (GPU builds)

**OptiX is opt-in in a build**: `tools/configure_cycles.sh` only uses it with `CYCLES_OPTIX=on`, and `tools/make_rpm.sh` refuses such a build unless `RPM_OPTIX=on`. The rest of this section is what the decision depends on.

A build with OptiX compiles the headers of the OptiX 8.0 SDK into `hdHouCycles.so`. They come from NVIDIA's `NVIDIA/optix-dev` repository, are fetched at build time, and are not part of this repository. Their licence is NVIDIA's *Software Developer Kits, Samples and Tools License Agreement (with distribution rights)*, which is not an open source licence. The points a publisher of the packages should read themselves (this is not legal advice):

- §1.1(ii): binary distribution is allowed for use on supported hardware, with terms for recipients consistent with the agreement.
- §1.5: NVIDIA asks for a notification before use of DesignWorks software in a commercial application.
- §2.1(xii): the licensed software must not be made subject to an open source licence. `LICENSE` and `NOTICE` of this project apply to this project's code, not to those headers.

Blender publishes builds combining Cycles under Apache-2.0 with OptiX in the same way, but that does not settle it for this project. A default build has none of those headers; the CUDA toolkit's own licence still governs what its compiler produces.
