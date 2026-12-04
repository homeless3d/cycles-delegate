#!/usr/bin/env bash
# Renders tests/scenes/<name>/scene.usda with husk using the installed delegate.
# Usage: run_test.sh <name> [HFS=/opt/hfs21.0] [INSTALL=install/hfs21]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
NAME=${1:?scene name}; HFS=${2:-/opt/hfs21.0}; INSTALL=${3:-$ROOT/install/$(basename "$HFS" .0)}
OUT=$ROOT/tests/out/$(basename "$HFS" .0)/$NAME; mkdir -p "$OUT"
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"  # Houdini libs such as OIDN rely on it (bogus RUNPATH)
# Packages are skipped: an installed RPM (a package in $HFS/packages) would register its delegate first. The stock KineFX and APEX
# packages only add their folder, which is added here: the Feather procedural's SOP graph needs KineFX nodes (M09_feather_procedural)
export HOUDINI_PATH="$INSTALL/houdini;$HFS/packages/kinefx;$HFS/packages/apex;&" HOUDINI_PACKAGE_SKIP=1
export OCIO=${OCIO:-$(ls "$HFS"/packages/ocio/houdini-config-*.ocio | head -1)}  # what the skipped stock package sets
# husk 22 renders the stage's startTimeCode, husk 21 always frame 1 (-f): pass the authored frame to both
FRAME=$(sed -n 's/^ *startTimeCode = \([0-9.-]*\).*/\1/p' "$ROOT/tests/scenes/$NAME/scene.usda" | head -1)
rm -f "$OUT/$NAME${RENDERER:+.$RENDERER}.exr"  # a stale image must never satisfy the check
${HUSK_PRELOAD:+env LD_PRELOAD="$HUSK_PRELOAD"} husk ${FRAME:+-f "$FRAME"} --renderer "${RENDERER:-HdHouCyclesPlugin}" -o "$OUT/$NAME${RENDERER:+.$RENDERER}.exr" "$ROOT/tests/scenes/$NAME/scene.usda" 2>&1 | tee "$OUT/husk.log"
[ -f "$ROOT/tests/scenes/$NAME/check.py" ] && "$ROOT/tools/ci_retry.sh" -s -- hython "$ROOT/tests/scenes/$NAME/check.py" "$OUT/$NAME${RENDERER:+.$RENDERER}.exr"
