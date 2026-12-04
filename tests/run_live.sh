#!/usr/bin/env bash
# Live-edit tests (tests/live/): edit a stage between renders through the delegate, without GL.
# Usage: run_live.sh [HFS=/opt/hfs21.0] [scenario ...]
# exit 77 when this tree has no build/hou-<TAG> (a fresh git worktree, or a checkout that was never built): the scenarios
#         did not run, which is not a failure of the delegate. run_all.sh reports it as SKIP and says how to build.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HFS=${1:-/opt/hfs21.0}; shift || true
TAG=$(basename "$HFS" .0); INSTALL=$ROOT/install/$TAG
BENCH=$ROOT/build/hou-$TAG/hdHouCyclesBench.so
if [ ! -f "$ROOT/build/hou-$TAG/build.ninja" ]; then
  echo "run_live: $ROOT/build/hou-$TAG is not configured, so the live-edit scenarios cannot run here." >&2
  echo "run_live: build the plugin in this tree: tools/build.sh $HFS   (a git worktree does not inherit the build)" >&2
  exit 77
fi
ninja -C "$ROOT/build/hou-$TAG" hdHouCyclesBench >/dev/null
[ -f "$BENCH" ] || { echo "run_live: ninja did not produce $BENCH" >&2; exit 77; }
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export HOUDINI_PATH="$INSTALL/houdini;&" HOUDINI_PACKAGE_SKIP=1  # an installed RPM (a package in $HFS/packages) would register its delegate first
export OCIO=${OCIO:-$(ls "$HFS"/packages/ocio/houdini-config-*.ocio | head -1)}  # what the skipped stock package sets
export PXR_PLUGINPATH_NAME="$INSTALL/houdini/dso/usd_plugins"
exec "$ROOT/tools/ci_retry.sh" -s -- hython "$ROOT/tests/live/live.py" "$BENCH" "$@"  # hython alone: a silent exit 139 at start is retried
