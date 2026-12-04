#!/usr/bin/env bash
# Apply this project's patches to the Cycles checkout (idempotent).
#  - third_party/atomic/atomic_ops.h -> patches/cycles/atomic_ops.h (Apache-2.0 replacement for the
#    GPL-marked header); the now unreferenced third_party/atomic/intern/ directory is removed
#  - third_party/sky/source/sky_float3.h -> patches/cycles/sky_float3.h (original replacement of a GPL-marked helper)
#  - third_party/sky/CMakeLists.txt: stale "GPL LICENSE BLOCK" comment replaced (build script only)
#  - src/kernel/CMakeLists.txt: OptiX PTX for sm_75 instead of sm_50
#  - patches/cycles/*.patch: features Cycles lacks (see docs/gpu.md and each patch's header)
# Usage: patch_cycles.sh [cycles_src_dir]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
CY=${1:-$ROOT/third_party/cycles-v4.4.0}
[ -d "$CY/third_party/atomic" ] || { echo "patch_cycles: no Cycles checkout at $CY" >&2; exit 1; }

# Only touch what differs: a new time stamp on these headers would rebuild the whole core
put() { cmp -s "$1" "$2" || install -m 644 "$1" "$2"; }
put "$ROOT/patches/cycles/atomic_ops.h" "$CY/third_party/atomic/atomic_ops.h"
rm -rf "$CY/third_party/atomic/intern"

# The Nishita sky model's float3 helper carries a GPL-2.0-or-later comment: use our own
put "$ROOT/patches/cycles/sky_float3.h" "$CY/third_party/sky/source/sky_float3.h"

SKY=$CY/third_party/sky/CMakeLists.txt
if grep -q 'BEGIN GPL LICENSE BLOCK' "$SKY"; then
  { printf '%s\n' '# SPDX-License-Identifier: Apache-2.0' \
      '# (build script only; the previous generic license block was removed, no functional change)'
    sed '1,/END GPL LICENSE BLOCK/d' "$SKY"; } > "$SKY.new"
  mv "$SKY.new" "$SKY"
fi
# CUDA 13 dropped sm_50: the OptiX kernels are PTX for the oldest architecture the toolkit still knows (RTX cards only)
grep -q -- '-arch=sm_50$' "$CY/src/kernel/CMakeLists.txt" && sed -i 's/-arch=sm_50$/-arch=sm_75/' "$CY/src/kernel/CMakeLists.txt"

# Changes to Cycles itself, one patch per feature, in name order. A patch can touch what an earlier one touched, so what
# is in is written down in the tree (a changed patch needs a fresh checkout: its older version cannot be taken out).
DONE=$CY/.applied_patches; touch "$DONE"
for p in "$ROOT"/patches/cycles/*.patch; do
  [ -e "$p" ] || continue
  sum=$(sha256sum "$p" | cut -d' ' -f1); name=$(basename "$p")
  grep -q "^$sum $name$" "$DONE" && continue
  if grep -q " $name$" "$DONE"; then
    echo "patch_cycles: $name changed since it was applied to $CY: start from a clean Cycles checkout" >&2; exit 1
  fi
  patch -d "$CY" -p1 -N -s < "$p"
  echo "$sum $name" >> "$DONE"
  echo "patch_cycles: $name"
done

echo "patch_cycles: applied to $CY"
