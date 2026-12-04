#!/usr/bin/env bash
# Times the sync of the scenes of tools/make_sync_bench_scenes.py: how long the prims hold the Cycles scene while they
# sync (locked_sync_s), from the creation of the delegate to the first render start (since_creation_s) and husk's whole run.
# Usage: tools/bench_sync.sh <HFS> [scene ...]      e.g. tools/bench_sync.sh /opt/hfs22.0 many_meshes instancer
# SCALE=0.25 makes smaller scenes. Needs the delegate installed in install/hfs<N> (tools/build.sh). Run on an idle machine.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HFS=${1:?HFS path, e.g. /opt/hfs22.0}; shift
TAG=$(basename "$HFS" .0); INSTALL=${INSTALL:-$ROOT/install/$TAG}
OUT=$ROOT/tests/out/sync_bench; SCALE=${SCALE:-1.0}
[ -f "$OUT/.scale-$SCALE" ] || { rm -rf "$OUT"; python3 "$ROOT/tools/make_sync_bench_scenes.py" "$OUT" --scale "$SCALE" >/dev/null; touch "$OUT/.scale-$SCALE"; }
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export HOUDINI_PATH="$INSTALL/houdini;&" HOUDINI_PACKAGE_SKIP=1
export OCIO=${OCIO:-$(ls "$HFS"/packages/ocio/houdini-config-*.ocio | head -1)}
export HD_HOU_CYCLES_SYNC_TIMING=1
[ $# -gt 0 ] || set -- many_meshes many_subd many_curves instancer moving_meshes
printf '%-14s %14s %18s %10s\n' scene locked_sync_s since_creation_s husk_s
for scene in "$@"; do
  start=$(date +%s.%N)
  log=$(husk -f 1 --renderer HdHouCyclesPlugin -o "$OUT/$scene.$TAG.exr" "$OUT/$scene.usda" 2>&1) || { echo "$scene: husk failed"; echo "$log" | tail -n 5; continue; }
  end=$(date +%s.%N)
  line=$(echo "$log" | grep -m1 '^\[sync-timing\]' || true)
  printf '%-14s %14s %18s %10.1f\n' "$scene" "$(echo "$line" | sed -n 's/.*locked_sync_s=\([0-9.]*\).*/\1/p')" \
    "$(echo "$line" | sed -n 's/.*since_creation_s=\([0-9.]*\).*/\1/p')" "$(echo "$end - $start" | bc)"
done
