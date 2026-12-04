#!/usr/bin/env bash
# Full build for one Houdini version: Cycles core -> plugin -> install -> M00 test.
# Usage: tools/build.sh <HFS> [--no-test]     e.g. tools/build.sh /opt/hfs21.0
set -euo pipefail
HFS=${1:?HFS path}; ROOT=$(cd "$(dirname "$0")/.." && pwd)
TAG=$(basename "$HFS" .0)                       # hfs21 / hfs22
CY=$ROOT/build/cycles-$TAG; PL=$ROOT/build/hou-$TAG

# Every time: new patches and new options must reach an existing build tree (nothing rebuilds if nothing changed)
"$ROOT/tools/configure_cycles.sh" "$HFS" "$CY" >/dev/null
CUEW=$(ninja -C "$CY" -t targets all | grep -o '^extern_cuew' || true)  # not in a CYCLES_GPU=off core
OSL=$(ninja -C "$CY" -t targets all | grep -oE '^(cycles_kernel_osl|cycles_osl_shaders)' || true)  # not in a CYCLES_OSL=off core
export LD_LIBRARY_PATH=$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}  # oslc, for Cycles' shaders, links Houdini's OIIO
ninja -C "$CY" -j"${JOBS:-6}" cycles_session cycles_scene cycles_graph cycles_bvh cycles_device cycles_kernel \
  cycles_subd cycles_integrator cycles_util extern_sky extern_libc_compat $CUEW $OSL

cmake -S "$ROOT" -B "$PL" -G Ninja -DHOUDINI_ROOT="$HFS" -DCYCLES_BUILD_DIR="$CY" \
  -DCMAKE_INSTALL_PREFIX="$ROOT/install/$TAG" \
  ${HOU_CYCLES_CPU_FLAGS:+"-DHOU_CYCLES_CPU_FLAGS=${HOU_CYCLES_CPU_FLAGS// /;}"}
ninja -C "$PL" -j"${JOBS:-6}"
# Native shader nodes: the HDA is not shipped, it is generated here with the Houdini being built against
HDA=$ROOT/src/houdini/otls/HdHouCycles.hda
mkdir -p "$(dirname "$HDA")"
if [ ! -f "$HDA" ] || [ "$ROOT/src/houdini/cycles_nodes.json" -nt "$HDA" ] || [ "$ROOT/tools/gen_cycles_hda.py" -nt "$HDA" ]; then
  (cd "$HFS" && set +u && source ./houdini_setup >/dev/null && cd "$ROOT" &&
     hython tools/gen_cycles_hda.py src/houdini/cycles_nodes.json "$HDA") ||
    echo "warning: hython failed (is a Houdini license available?)" >&2
  [ -f "$HDA" ] || echo "warning: $HDA was not generated; the build has no native Cycles shader nodes" >&2
fi

cmake --install "$PL" >/dev/null

[ "${2:-}" = "--no-test" ] || "$ROOT/tests/run_test.sh" M00_loads "$HFS"
