#!/usr/bin/env bash
# Renders test scenes with Karma (BRAY_HdKarma) and Cycles (HdHouCyclesPlugin) at the same pixel samples and
# compares wall time and image difference. Run on an otherwise idle machine.
# Usage: tools/benchmark.sh <HFS> [benchmark.py options]
#   e.g. tools/benchmark.sh /opt/hfs21.0 --samples 64 --scale 8 --repeat 3 --md out/h21.md
# Needs the delegate installed in install/hfs<N> (tools/build.sh). See tools/benchmark.py --help.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HFS=${1:?HFS path, e.g. /opt/hfs21.0}; shift
INSTALL=${INSTALL:-$ROOT/install/$(basename "$HFS" .0)}
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export HOUDINI_PATH="$INSTALL/houdini;&" HOUDINI_PACKAGE_SKIP=1  # an installed RPM (a package in $HFS/packages) would register its delegate first
export OCIO=${OCIO:-$(ls "$HFS"/packages/ocio/houdini-config-*.ocio | head -1)}  # what the skipped stock package sets
exec hython "$ROOT/tools/benchmark.py" --hfs "$HFS" "$@"
